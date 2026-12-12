//! Replay contiguous or segmented edits against a sealed checkpoint image.
use pyo3::buffer::{PyBuffer, ReadOnlyCell};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use std::collections::{BTreeSet, HashMap, HashSet};
use std::sync::Arc;

type Words = Vec<u32>;
type Rule = (Vec<(bool, Words)>, Words);
type Fault = (&'static str, usize, Words, Words);
// Slots index the two mandatory floating hypotheses of an imported DV pair.
type DvSpec = (
    HashSet<u32>,
    HashSet<(u32, u32)>,
    HashMap<usize, Vec<(usize, usize)>>,
);
type StackRows = Vec<(usize, Vec<usize>)>;

#[derive(Default)]
struct Checkpoints {
    // Every Python checkpoint can share the same immutable formula tuple.
    formulas: HashMap<Words, usize>,
    stacks: StackRows,
}

impl Checkpoints {
    fn record(&mut self, offset: usize, stack: &[Words]) {
        let ids = stack
            .iter()
            .map(|row| {
                if let Some(id) = self.formulas.get(row) {
                    return *id;
                }
                let id = self.formulas.len();
                self.formulas.insert(row.clone(), id);
                id
            })
            .collect();
        self.stacks.push((offset, ids));
    }

    fn into_rows(self) -> (Vec<Words>, StackRows) {
        let mut formulas = vec![Words::new(); self.formulas.len()];
        for (formula, id) in self.formulas {
            formulas[id] = formula;
        }
        (formulas, self.stacks)
    }
}
type SeedEdit = (usize, usize, Words);
type Verdict = (usize, usize, Option<Fault>);
type RevisionVerdict = (usize, usize, Option<Fault>, Option<usize>);
type Cells<'a> = &'a [ReadOnlyCell<u32>];

struct Rows<'a> {
    offsets: Cells<'a>,
    data: Cells<'a>,
}

impl<'a> Rows<'a> {
    fn row(&self, index: usize) -> PyResult<Cells<'a>> {
        let range = self
            .offsets
            .get(index..)
            .and_then(|s| s.get(..2))
            .ok_or_else(|| PyValueError::new_err("invalid row index"))?;
        self.data
            .get(range[0].get() as usize..range[1].get() as usize)
            .ok_or_else(|| PyValueError::new_err("invalid row offsets"))
    }
}

struct Image<'a> {
    proof: Cells<'a>,
    formulas: Rows<'a>,
    checkpoints: Rows<'a>,
}

impl<'a> Image<'a> {
    fn open(data: Cells<'a>) -> PyResult<Self> {
        let header = data
            .get(..6)
            .ok_or_else(|| PyValueError::new_err("short image"))?;
        if header[0].get() != 6 || header[5].get() as usize != data.len() {
            return Err(PyValueError::new_err("invalid image size"));
        }
        let part = |i: usize| {
            data.get(header[i].get() as usize..header[i + 1].get() as usize)
                .ok_or_else(|| PyValueError::new_err("invalid section offsets"))
        };
        Ok(Self {
            proof: part(0)?,
            formulas: Rows {
                offsets: part(1)?,
                data: part(2)?,
            },
            checkpoints: Rows {
                offsets: part(3)?,
                data: part(4)?,
            },
        })
    }

    fn checkpoint(&self, pos: usize) -> PyResult<Cells<'a>> {
        self.checkpoints.row(pos.div_ceil(64))
    }

    fn matches(&self, pos: usize, stack: &[Words]) -> PyResult<bool> {
        let ids = self.checkpoint(pos)?;
        if ids.len() != stack.len() {
            return Ok(false);
        }
        for (id, current) in ids.iter().zip(stack) {
            let old = self.formulas.row(id.get() as usize)?;
            if old.len() != current.len()
                || !old
                    .iter()
                    .map(ReadOnlyCell::get)
                    .eq(current.iter().copied())
            {
                return Ok(false);
            }
        }
        Ok(true)
    }
}

const EDIT_STRIDE: usize = 64;

#[derive(Clone, Copy, PartialEq)]
enum Placement {
    Last,
    Middle,
    ThreeQuarters,
    Rolling,
}

// A private replay stack for one attempt. Each formula has a length word,
// so the word budget bounds both the token payload and the stack shape.
#[pyclass]
struct EditedPrefix {
    owner: Arc<()>,
    limit: usize,
    placement: Placement,
    words: Words,
    #[pyo3(get)]
    position: Option<usize>,
    captures: std::ops::Range<usize>,
    #[pyo3(get)]
    saves: usize,
    #[pyo3(get)]
    copied_words: usize,
    #[pyo3(get)]
    restores: usize,
}

#[pymethods]
impl EditedPrefix {
    #[pyo3(signature = (start, inserted, *, prefix_unchanged=false))]
    fn before_edit(&mut self, start: usize, inserted: usize, prefix_unchanged: bool) {
        // position counts completed steps. An edit exactly there preserves them.
        if !prefix_unchanged && self.position.is_some_and(|position| position > start) {
            self.position = None;
            self.words.clear();
        }
        let end = start.saturating_add(inserted);
        self.captures = if inserted < EDIT_STRIDE {
            0..0
        } else {
            match self.placement {
                Placement::Last => end - 1..end,
                Placement::Middle | Placement::ThreeQuarters => {
                    let offset = if self.placement == Placement::Middle {
                        inserted / 2
                    } else {
                        inserted - inserted.div_ceil(4)
                    };
                    let pos = start.saturating_add(offset);
                    pos..pos.saturating_add(1)
                }
                Placement::Rolling => start.saturating_add(EDIT_STRIDE)..end,
            }
        };
    }

    #[getter]
    fn allocated_words(&self) -> usize {
        self.words.capacity()
    }
}

impl EditedPrefix {
    fn next_capture(&self, from: usize) -> Option<usize> {
        let skip = from
            .saturating_sub(self.captures.start)
            .div_ceil(EDIT_STRIDE);
        self.captures.clone().step_by(EDIT_STRIDE).nth(skip)
    }

    fn save(&mut self, pos: usize, stack: &[Words]) {
        self.captures.start = pos.saturating_add(EDIT_STRIDE);
        let mut size = 0;
        for row in stack {
            if row.len() >= self.limit - size {
                return;
            }
            size += 1 + row.len();
        }
        self.words.clear();
        self.words.reserve_exact(size);
        for row in stack {
            self.words.push(row.len() as u32);
            self.words.extend_from_slice(row);
        }
        self.position = Some(pos);
        self.saves += 1;
        self.copied_words += size;
    }

    fn restore(&mut self) -> Vec<Words> {
        self.restores += 1;
        let mut words = self.words.as_slice();
        let mut stack = Vec::new();
        while let Some((&length, rest)) = words.split_first() {
            let (formula, tail) = rest.split_at(length as usize);
            stack.push(formula.to_vec());
            words = tail;
        }
        stack
    }
}

#[pyclass]
pub struct PackedKernel {
    owner: Arc<()>,
    image: PyBuffer<u32>,
    hypotheses: Vec<Option<Words>>,
    rules: Vec<Option<Rule>>,
    goal: Words,
    dv: Option<DvSpec>,
}

#[pymethods]
impl PackedKernel {
    #[new]
    #[pyo3(signature = (image, hypotheses, rules, goal, *, dv=None))]
    fn new(
        image: PyBuffer<u32>,
        hypotheses: Vec<Option<Words>>,
        rules: Vec<Option<Rule>>,
        goal: Words,
        dv: Option<DvSpec>,
    ) -> PyResult<Self> {
        if !image.readonly()
            || hypotheses.len() != rules.len()
            || rules
                .iter()
                .flatten()
                .flat_map(|r| &r.0)
                .any(|(f, v)| *f && v.len() != 2)
        {
            return Err(PyValueError::new_err("invalid packed replay inputs"));
        }
        if let Some((_, active, pairs)) = &dv {
            if active.iter().any(|(x, y)| x >= y) {
                return Err(PyValueError::new_err("invalid active DV pair"));
            }
            for (id, slots) in pairs {
                let Some(Some((hyps, _))) = rules.get(*id) else {
                    return Err(PyValueError::new_err("invalid DV rule"));
                };
                for &(x, y) in slots {
                    if x == y
                        || ![x, y]
                            .iter()
                            .all(|&i| matches!(hyps.get(i), Some((true, _))))
                    {
                        return Err(PyValueError::new_err("invalid DV hypothesis slot"));
                    }
                }
            }
        }
        Ok(Self {
            dv,
            owner: Arc::new(()),
            image,
            hypotheses,
            rules,
            goal,
        })
    }

    #[pyo3(signature = (limit, *, midpoint=false, placement=None))]
    fn new_prefix_cache(
        &self,
        limit: usize,
        midpoint: bool,
        placement: Option<&str>,
    ) -> PyResult<EditedPrefix> {
        if !(1..=16384).contains(&limit) {
            return Err(PyValueError::new_err(
                "expected a prefix budget of 1 to 16384 words",
            ));
        }
        // Older benchmark adapters request the midpoint with a boolean keyword.
        let placement = match (midpoint, placement) {
            (true, None) | (false, Some("middle")) => Placement::Middle,
            (false, None | Some("last")) => Placement::Last,
            (false, Some("three_quarters")) => Placement::ThreeQuarters,
            (false, Some("rolling")) => Placement::Rolling,
            _ => {
                return Err(PyValueError::new_err(
                    "expected one known checkpoint placement",
                ))
            }
        };
        Ok(EditedPrefix {
            owner: self.owner.clone(),
            limit,
            placement,
            words: Vec::new(),
            position: None,
            captures: 0..0,
            saves: 0,
            copied_words: 0,
            restores: 0,
        })
    }

    fn check(
        &self,
        py: Python<'_>,
        begin: usize,
        end: usize,
        patch: Words,
        warm: bool,
        suffix: bool,
    ) -> PyResult<Verdict> {
        let (checked, reused, fault, _) =
            self.check_revision(py, begin, end, patch, warm, suffix, None, None)?;
        Ok((checked, reused, fault))
    }

    // The adapter binds a seed stack to a current prefix only after exact
    // convergence on this image and truncates its validity on every edit.
    #[pyo3(signature = (begin, end, patch, warm, suffix, resume=None, prefix=None))]
    fn check_revision(
        &self,
        py: Python<'_>,
        begin: usize,
        end: usize,
        patch: Words,
        warm: bool,
        suffix: bool,
        resume: Option<(usize, usize)>,
        mut prefix: Option<PyRefMut<'_, EditedPrefix>>,
    ) -> PyResult<RevisionVerdict> {
        self.replay_edit(
            py,
            begin,
            end,
            patch,
            warm,
            suffix,
            resume,
            prefix.as_deref_mut(),
            None,
        )
    }

    // Return the checkpoints that a Python Attempt needs for its next edit or budget.
    fn check_recording(
        &self,
        py: Python<'_>,
        begin: usize,
        end: usize,
        patch: Words,
        warm: bool,
        suffix: bool,
    ) -> PyResult<(RevisionVerdict, (Vec<Words>, StackRows))> {
        let mut points = Checkpoints::default();
        let verdict = self.replay_edit(
            py,
            begin,
            end,
            patch,
            warm,
            suffix,
            None,
            None,
            Some(&mut points),
        )?;
        Ok((verdict, points.into_rows()))
    }

    #[pyo3(signature = (segments, warm, suffix, resume=None, prefix=None))]
    fn check_segments(
        &self,
        py: Python<'_>,
        segments: Vec<SeedEdit>,
        warm: bool,
        suffix: bool,
        resume: Option<(usize, usize)>,
        mut prefix: Option<PyRefMut<'_, EditedPrefix>>,
    ) -> PyResult<RevisionVerdict> {
        let image = self.open_image(py)?;
        let original = image.proof;
        let begin = segments.first().map_or(0, |s| s.0);
        let mut seed_end = 0;
        let mut tail = 0;
        let mut spans = Vec::with_capacity(segments.len());
        for (left, right, labels) in segments {
            if left < seed_end || left > right || right > original.len() {
                return Err(PyValueError::new_err("unordered or invalid seed segment"));
            }
            let position = tail + (left - seed_end);
            tail = position + labels.len();
            spans.push((position, right, labels));
            seed_end = right;
        }
        // The stack checker may seek back to a checkpoint after finding the
        // common prefix. Seed gaps are read directly from the mapped image.
        let label_at = |pos: usize| {
            let split = spans.partition_point(|span| span.0 <= pos);
            if split == 0 {
                return original[pos].get();
            }
            let (position, right, labels) = &spans[split - 1];
            let offset = pos - position;
            if offset < labels.len() {
                labels[offset]
            } else {
                original[right + (offset - labels.len())].get()
            }
        };
        self.replay(
            &image,
            begin..seed_end,
            tail,
            warm,
            suffix,
            resume,
            prefix.as_deref_mut(),
            None,
            label_at,
        )
    }
}

impl PackedKernel {
    fn replay_edit(
        &self,
        py: Python<'_>,
        begin: usize,
        end: usize,
        patch: Words,
        warm: bool,
        suffix: bool,
        resume: Option<(usize, usize)>,
        prefix: Option<&mut EditedPrefix>,
        points: Option<&mut Checkpoints>,
    ) -> PyResult<RevisionVerdict> {
        let image = self.open_image(py)?;
        let original = image.proof;
        if begin > end || end > original.len() {
            return Err(PyValueError::new_err("bad patch range"));
        }
        let tail = begin + patch.len();
        let label_at = |pos: usize| {
            if pos < begin {
                original[pos].get()
            } else if pos < tail {
                patch[pos - begin]
            } else {
                original[end + (pos - tail)].get()
            }
        };
        self.replay(
            &image,
            begin..end,
            tail,
            warm,
            suffix,
            resume,
            prefix,
            points,
            label_at,
        )
    }

    fn open_image<'a>(&'a self, py: Python<'a>) -> PyResult<Image<'a>> {
        Image::open(
            self.image
                .as_slice(py)
                .ok_or_else(|| PyValueError::new_err("non-contiguous image"))?,
        )
    }

    fn replay(
        &self,
        image: &Image<'_>,
        interval: std::ops::Range<usize>,
        tail: usize,
        warm: bool,
        suffix: bool,
        resume: Option<(usize, usize)>,
        mut prefix: Option<&mut EditedPrefix>,
        mut points: Option<&mut Checkpoints>,
        label_at: impl Fn(usize) -> u32,
    ) -> PyResult<RevisionVerdict> {
        let original = image.proof;
        let begin = interval.start;
        let end = interval.end;
        let length = tail + (original.len() - end);
        let mut keep = begin;
        if warm {
            while keep < length.min(original.len()) && original[keep].get() == label_at(keep) {
                keep += 1;
            }
        }
        let start = if !warm {
            0
        } else if keep == original.len() {
            keep
        } else {
            keep / 64 * 64
        };
        let (start, seed_stack) = match resume {
            Some((pos, seed))
                if !warm || pos > length || seed > original.len() || !seed.is_multiple_of(64) =>
            {
                return Err(PyValueError::new_err("invalid revision checkpoint"));
            }
            Some((pos, seed)) if pos > start => (pos, seed),
            _ => (start, start),
        };
        if prefix
            .as_ref()
            .is_some_and(|p| !Arc::ptr_eq(&p.owner, &self.owner))
        {
            return Err(PyValueError::new_err("prefix belongs to another kernel"));
        }
        let mut stack = Vec::new();
        let mut start = start;
        if let Some(saved) = prefix
            .as_mut()
            .filter(|p| warm && p.position.is_some_and(|pos| pos > start && pos <= length))
        {
            start = saved.position.unwrap();
            stack = saved.restore();
        } else {
            for id in image.checkpoint(seed_stack)? {
                stack.push(
                    image
                        .formulas
                        .row(id.get() as usize)?
                        .iter()
                        .map(ReadOnlyCell::get)
                        .collect::<Words>(),
                );
            }
        }
        let mut capture = prefix.as_ref().and_then(|p| {
            // The seed or private checkpoint already supplies the stack at start.
            let skip_restored = usize::from(p.placement == Placement::Rolling);
            p.next_capture(start.saturating_add(skip_restored))
        });
        for pos in start..length {
            if capture == Some(pos) {
                if let Some(saved) = prefix.as_mut() {
                    saved.save(pos, &stack);
                    capture = saved.next_capture(pos + 1);
                }
            }
            let id = label_at(pos) as usize;
            let fail = |code, expected, actual| {
                Ok((
                    pos + 1 - start,
                    start,
                    Some((code, pos, expected, actual)),
                    None,
                ))
            };
            if let Some(hyp) = self.hypotheses.get(id).and_then(Option::as_ref) {
                stack.push(hyp.clone());
            } else if let Some((hyps, expr)) = self.rules.get(id).and_then(Option::as_ref) {
                let Some(base) = stack.len().checked_sub(hyps.len()) else {
                    return fail("stack_underflow", vec![], vec![]);
                };
                let mut bindings = Vec::new();
                for ((floating, formal), value) in hyps.iter().zip(&stack[base..]) {
                    if *floating {
                        if value.first() != formal.first() {
                            return fail(
                                "floating_type",
                                formal[..1].to_vec(),
                                value.iter().take(1).copied().collect(),
                            );
                        }
                        bindings.push((formal[1], &value[1..]));
                    }
                }
                let subst = |formula: &[u32]| {
                    let mut result = Vec::new();
                    for token in formula {
                        if let Some((_, replacement)) = bindings.iter().find(|(v, _)| v == token) {
                            result.extend_from_slice(replacement);
                        } else {
                            result.push(*token);
                        }
                    }
                    result
                };
                for ((floating, formal), value) in hyps.iter().zip(&stack[base..]) {
                    if !floating {
                        let expected = subst(formal);
                        if expected != *value {
                            return fail("essential_mismatch", expected, value.clone());
                        }
                    }
                }
                if let Some((variables, allowed, pairs)) = &self.dv {
                    if let Some(slots) = pairs.get(&id) {
                        let vars = |slot: usize| {
                            stack[base + slot][1..]
                                .iter()
                                .copied()
                                .filter(|t| variables.contains(t))
                                .collect::<BTreeSet<_>>()
                        };
                        for &(x, y) in slots {
                            let right = vars(y);
                            for a in vars(x) {
                                for &b in &right {
                                    if !allowed.contains(&(a.min(b), a.max(b))) {
                                        return fail(
                                            "disjoint_violation",
                                            vec![hyps[x].1[1], hyps[y].1[1]],
                                            vec![a, b],
                                        );
                                    }
                                }
                            }
                        }
                    }
                }
                let result = subst(expr);
                stack.truncate(base);
                stack.push(result);
            } else {
                return fail("invisible_reference", vec![], vec![]);
            }
            let next = pos + 1;
            let aligned_tail =
                suffix && warm && next >= tail && (end + (next - tail)).is_multiple_of(64);
            if aligned_tail && next < length {
                let old = end + (next - tail);
                if image.matches(old, &stack)? {
                    let checked = next - start;
                    return Ok((checked, length - checked, None, Some(old)));
                }
            }
            if let Some(out) = points.as_deref_mut() {
                if next.is_multiple_of(64) || next == length || aligned_tail {
                    out.record(next, &stack);
                }
            }
        }
        let fault = if stack.len() != 1 || stack[0] != self.goal {
            Some((
                if stack.len() != 1 {
                    "final_stack_size"
                } else {
                    "conclusion_mismatch"
                },
                length,
                self.goal.clone(),
                stack.pop().unwrap_or_default(),
            ))
        } else {
            None
        };
        Ok((length - start, start, fault, None))
    }
}

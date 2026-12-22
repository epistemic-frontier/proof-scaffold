//! A single writer retains just the previous accepted revision. All borrowed
//! strings are rebound before review. No row number is a cross-revision identity.
use super::{matches, walk, Binding, Lexer, Scope, State};
use crate::{output, review, Declaration, Hypothesis, Note, Row, Rows, Run, Symbol};
use std::collections::HashSet;
use std::io::Read;
use std::mem;
use std::ops::Range;
use std::path::Path;
use std::time::Instant;

mod source;

const TARGET: usize = 64 * 1024;
const PREFIX: usize = 48;

// A mark is always outside a local scope, just after $. or $}, or at byte 0.
#[derive(Default, Clone, Copy)]
struct Mark {
    byte: usize,
    line: usize,
    d: Row,
    h: Row,
    roots: usize,
    groups: usize,
    owners: usize,
    owner: Option<Row>,
}

impl Mark {
    fn at(byte: usize, lex: &Lexer<'_>, s: &State<'_>) -> Self {
        Self {
            byte,
            line: lex.line.max(1),
            d: s.facts.declarations.len(),
            h: s.facts.hypotheses.len(),
            roots: s.scopes[0].hypotheses.len(),
            groups: s.scopes[0].groups.len(),
            owners: lex.owners.len(),
            owner: lex.owner,
        }
    }
}

struct Block {
    start: Mark,
    end: Mark,
    // Sorted symbols include negative dependencies on absent floating hypotheses.
    variables: Vec<Symbol>,
    // The input bound leaves u32::MAX free for an active hypothesis.
    // Keep even unused compressed slots. Absent bindings reject reuse.
    reads: Vec<(Symbol, u32)>,
}

impl Block {
    fn build(start: Mark, end: Mark, s: &State<'_>) -> Self {
        let f = &s.facts;
        let mut variables = Vec::new();
        for &i in &s.scopes[0].hypotheses[..start.roots] {
            if f.hypotheses[i].kind == "$e" {
                variables.extend_from_slice(&f.hypotheses[i].formula);
            }
        }
        let mut references = Vec::new();
        for d in &f.declarations[start.d..end.d] {
            variables.extend_from_slice(&d.formula);
            if let Some(p) = &d.proof {
                references.extend_from_slice(&p.references);
            }
        }
        variables.sort_unstable();
        variables.dedup();
        variables.shrink_to_fit();
        references.sort_unstable();
        references.dedup();
        let local: HashSet<_> = f.hypotheses[start.h..end.h]
            .iter()
            .map(|h| h.label)
            .collect();
        let mut reads = Vec::new();
        for name in references {
            if local.contains(&name) {
                continue;
            }
            let binding = f.label_row(name);
            if binding.is_some_and(|id| id >= start.d) {
                continue;
            }
            reads.push((
                name,
                binding
                    .filter(|&id| f.declarations[id].kind != "$e")
                    .map_or(u32::MAX, |id| id as u32),
            ));
        }
        reads.shrink_to_fit();
        Self {
            start,
            end,
            variables,
            reads,
        }
    }
}

#[derive(Default)]
struct Previous {
    text: String,
    blocks: Vec<Option<Block>>,
    // The text field of each note is empty here. Spans are offsets in text.
    decls: Vec<Declaration<'static>>,
    notes: Vec<Range<u32>>,
    hyps: Vec<Hypothesis>,
    root: Scope,
    root_hyps: Vec<Hypothesis>,
    owners: Vec<String>,
}

// One allocation for spellings and one for endpoints. Preserve the interner
// order, including the empty spelling. Never borrow a released source.
#[derive(Default)]
struct Spellings {
    bytes: String,
    ends: Vec<usize>,
}

impl Spellings {
    fn len(&self) -> usize {
        self.ends.len()
    }

    fn iter(&self) -> impl Iterator<Item = &str> {
        let mut start = 0;
        self.ends.iter().map(move |&end| {
            let word = &self.bytes[start..end];
            start = end;
            word
        })
    }

    fn copy(words: &[&str]) -> Self {
        let mut bytes = String::with_capacity(words.iter().map(|w| w.len()).sum());
        let mut ends = Vec::with_capacity(words.len());
        for w in words {
            bytes.push_str(w);
            ends.push(bytes.len());
        }
        Self { bytes, ends }
    }

    fn append(&mut self, other: Self) {
        if self.ends.is_empty() {
            *self = other;
        } else if !other.ends.is_empty() {
            let base = self.bytes.len();
            if self.bytes.capacity() - base < other.bytes.len() {
                self.bytes.reserve_exact(other.bytes.len() + base / 32);
            }
            if self.ends.capacity() - self.len() < other.ends.len() {
                self.ends.reserve_exact(other.ends.len() + self.len() / 32);
            }
            self.bytes.push_str(&other.bytes);
            self.ends
                .extend(other.ends.into_iter().map(|end| base + end));
        }
    }
}

#[derive(Default)]
pub struct Session {
    // A bounded dictionary shared by the current pair of revisions. The
    // interner is rebuilt with these exact spellings, in the same order.
    pool: Spellings,
    saved: Previous,
}

#[derive(Default, Debug)]
pub struct Stats {
    pub blocks: usize,
    pub hits: usize,
    pub reused_bytes: usize,
    pub frames: usize,
    pub proofs: usize,
    pub total_frames: usize,
    pub total_proofs: usize,
    pub guards: usize,
    pub scope_misses: usize,
    pub owner_misses: usize,
    pub name_misses: usize,
    pub duplicate_misses: usize,
    pub resets: usize,
    pub fallbacks: usize,
}

#[derive(Default)]
struct Rebase {
    hypotheses: Vec<Row>,
    calls: Vec<Row>,
}

// A byte match still needs a balanced edge and all semantic guards.
struct Pass<'a> {
    text: &'a str,
    old: Previous,
    directory: source::Directory,
    mapping: Rebase,
    pending: Mark,
    last: Mark,
    blocks: Vec<Block>,
    stats: Stats,
}

impl<'a> Pass<'a> {
    fn new(text: &'a str, old: Previous, directory: source::Directory) -> Self {
        let mapping = Rebase {
            hypotheses: vec![usize::MAX; old.hyps.len()],
            calls: vec![usize::MAX; old.decls.len()],
        };
        Self {
            text,
            old,
            directory,
            mapping,
            pending: Mark {
                line: 1,
                ..Mark::default()
            },
            last: Mark {
                line: 1,
                ..Mark::default()
            },
            blocks: vec![],
            stats: Stats::default(),
        }
    }

    fn seal(&mut self, end: Mark, s: &State<'_>) {
        if end.byte - self.pending.byte >= PREFIX && end.d > self.pending.d {
            self.blocks.push(Block::build(self.pending, end, s));
        }
        self.pending = end;
    }

    fn edge(&mut self, lex: &mut Lexer<'a>, s: &mut State<'a>, offset: usize, barrier: bool) {
        if !s.facts.issues.is_empty() || s.facts.unavailable_calls.is_some() {
            return;
        }
        let mut here = Mark::at(offset, lex, s);
        if barrier || here.owners != self.last.owners || here.owner != self.last.owner {
            // Root hypothesis/constraint changes, constants and box transitions
            // always execute. Keep any preceding balanced run separately.
            self.seal(self.last, s);
            self.pending = here;
        } else if here.byte - self.pending.byte >= TARGET {
            self.seal(here, s);
        }
        while let Some(&idx) = self.directory.get(&here.byte) {
            // Source loading verified every byte. Only the parser knows whether
            // the new offset is a balanced edge with a complete trailing token.
            let b = self.old.blocks[idx].as_ref().unwrap();
            let end = here.byte + (b.end.byte - b.start.byte);
            if self.text[end..].starts_with(|c: char| !c.is_whitespace()) {
                break;
            }
            if !b.valid(&self.old, lex, s, &mut self.mapping, &mut self.stats) {
                break;
            }
            self.directory.remove(&here.byte);
            self.seal(here, s);
            let mut b = self.old.blocks[idx].take().unwrap();
            let end = b.restore(
                here,
                self.text,
                &mut self.old,
                s,
                &self.mapping,
                &mut self.stats,
            );
            lex.resume(&self.text[end.byte..], end.line);
            self.blocks.push(b);
            self.pending = end;
            here = end;
        }
        self.last = here;
    }
}

impl Block {
    fn valid(
        &self,
        old: &Previous,
        lex: &Lexer<'_>,
        s: &State<'_>,
        map: &mut Rebase,
        stats: &mut Stats,
    ) -> bool {
        stats.guards += 1;
        let a = self.start;
        let z = self.end;
        if a.owner.map(|i| &old.owners[i]) != lex.owner.map(|i| &lex.owners[i]) {
            stats.owner_misses += 1;
            return false;
        }
        let root = &s.scopes[0];
        if old.root.groups[..a.groups] != root.groups {
            stats.scope_misses += 1;
            return false;
        }
        let relevant =
            |h: &Hypothesis| h.kind == "$e" || self.variables.binary_search(&h.formula[1]).is_ok();
        let mut active = root
            .hypotheses
            .iter()
            .copied()
            .filter(|&i| relevant(&s.facts.hypotheses[i]));
        for (&i, h) in old.root.hypotheses[..a.roots].iter().zip(&old.root_hyps) {
            if !relevant(h) {
                continue;
            }
            let Some(current) = active.next().filter(|&j| s.facts.hypotheses[j] == *h) else {
                stats.scope_misses += 1;
                return false;
            };
            map.hypotheses[i] = current;
        }
        if active.next().is_some() {
            stats.scope_misses += 1;
            return false;
        }
        for &(symbol, prior) in &self.reads {
            match (prior, s.bindings.get(symbol)) {
                (u32::MAX, Binding::Hypothesis) => (),
                (i, Binding::Assertion(j)) if i != u32::MAX => map.calls[i as usize] = j as usize,
                _ => {
                    stats.name_misses += 1;
                    return false;
                }
            }
        }
        let Some(decls) = s.facts.declarations.prior(a.d..z.d) else {
            return false;
        };
        let Some(hyps) = s.facts.hypotheses.prior(a.h..z.h) else {
            return false;
        };
        if decls
            .iter()
            .any(|d| s.bindings.get(d.label) != Binding::Fresh)
            || hyps
                .iter()
                .any(|h| h.kind == "$f" && s.bindings.get(h.label) != Binding::Fresh)
        {
            stats.duplicate_misses += 1;
            return false;
        }
        true
    }

    fn restore<'a>(
        &mut self,
        here: Mark,
        text: &'a str,
        old: &mut Previous,
        s: &mut State<'a>,
        map: &Rebase,
        stats: &mut Stats,
    ) -> Mark {
        let a = self.start;
        let z = self.end;
        stats.hits += 1;
        stats.reused_bytes += z.byte - a.byte;
        let f = &mut s.facts;
        for i in a.h..z.h {
            let h = f.hypotheses.take_prior(i);
            if h.kind == "$f" {
                s.bindings.set(h.label, Binding::Closed);
            }
            f.hypotheses.push(h);
        }
        let row = |i: Row| {
            if i >= a.d {
                here.d + (i - a.d)
            } else {
                map.calls[i]
            }
        };
        for i in a.d..z.d {
            let mut d = f.declarations.take_prior(i);
            d.line = here.line + (d.line - a.line);
            d.owner = here.owner;
            d.earlier = None;
            if let Some(c) = &mut d.contract {
                stats.frames += 1;
                for h in &mut c.hypotheses {
                    *h = if *h >= a.h {
                        here.h + (*h - a.h)
                    } else {
                        map.hypotheses[*h]
                    };
                }
                s.bindings
                    .set(d.label, Binding::Assertion(f.declarations.len() as u32));
            } else {
                s.bindings.set(d.label, Binding::Closed);
            }
            if let Some(p) = &mut d.proof {
                stats.proofs += 1;
                for (target, _) in &mut p.calls {
                    *target = row(*target);
                }
            }
            let span = &old.notes[i];
            let note = if d.note.line == 0 {
                Note::default()
            } else {
                let offset = here.byte + (span.start as usize - a.byte);
                Note {
                    line: here.line + (d.note.line - a.line),
                    text: &text[offset..offset + span.len()],
                }
            };
            f.record_label(d.label);
            s.positions.push(usize::MAX);
            f.declarations.push(Declaration { note, ..d });
        }
        for (_, dst) in &mut self.reads {
            if *dst != u32::MAX {
                *dst = row(*dst as usize) as u32;
            }
        }
        self.start = here;
        self.end = Mark {
            byte: here.byte + (z.byte - a.byte),
            line: here.line + (z.line - a.line),
            d: f.declarations.len(),
            h: f.hypotheses.len(),
            ..here
        };
        self.end
    }
}

// Rebind notes as byte ranges. The recycled vectors own no source references
// between requests, including during a failed or partial read.
fn freeze(text: &str, state: State<'_>, blocks: Vec<Block>) -> Previous {
    let f = state.facts;
    let mut notes = Vec::with_capacity(f.declarations.len());
    let decls = f
        .declarations
        .into_vec()
        .into_iter()
        .map(|d| {
            let start = if d.note.line == 0 {
                0
            } else {
                d.note.text.as_ptr() as usize - text.as_ptr() as usize
            };
            notes.push(start as u32..(start + d.note.text.len()) as u32);
            let note = Note {
                line: d.note.line,
                text: "",
            };
            Declaration { note, ..d }
        })
        .collect();
    let root = state.scopes.into_iter().next().unwrap();
    let mut hyps = f.hypotheses.into_vec();
    // Root hypotheses outlive the write cursor. They are always reparsed.
    let root_hyps = root
        .hypotheses
        .iter()
        .map(|&i| mem::take(&mut hyps[i]))
        .collect();
    Previous {
        text: String::new(),
        blocks: blocks.into_iter().map(Some).collect(),
        decls,
        notes,
        hyps,
        root,
        root_hyps,
        owners: f.owners,
    }
}

impl Session {
    /// Read a new revision. No path or mtime shortcut, and no cached reports.
    pub fn lint(&mut self, path: &Path, targets: &[String]) -> Result<(Run, Stats), String> {
        let start = Instant::now();
        let path = path.canonicalize().map_err(|e| e.to_string())?;
        let name = crate::report_path(&path)?;
        let file = name.as_ref();
        let reader = std::fs::File::open(&path).map_err(|e| e.to_string())?;
        let hint = reader.metadata().map_or(0, |m| m.len() as usize);
        let opened = start.elapsed();
        let (mut run, stats) = self.request(file, reader, hint, targets, None)?;
        run.stages[0] += opened;
        Ok((run, stats))
    }

    /// A separate untimed differential pass can request the *actual* snapshot.
    pub fn inspect(
        &mut self,
        file: &str,
        text: String,
        targets: &[String],
    ) -> Result<(Run, Stats, Option<String>), String> {
        let mut audit = None;
        let (run, stats) =
            self.request(file, text.as_bytes(), text.len(), targets, Some(&mut audit))?;
        Ok((run, stats, audit))
    }

    fn request(
        &mut self,
        file: &str,
        reader: impl Read,
        hint: usize,
        targets: &[String],
        audit: Option<&mut Option<String>>,
    ) -> Result<(Run, Stats), String> {
        let start = Instant::now();
        let mut pool = mem::take(&mut self.pool);
        let mut old = mem::take(&mut self.saved);
        let (text, mut directory) =
            source::load(&mut old, reader, hint).map_err(|e| e.to_string())?;
        let begin = Instant::now();
        // Bound historical spellings, including deleted long tokens. Reset the
        // entire generation before any symbol could exceed the u32 interner.
        let limit = text.len().max(4096);
        let reset = pool.len().saturating_add(text.len()) > u32::MAX as usize
            // Keep the R19 reset policy even though the layout is smaller.
            || pool.bytes.len().saturating_add(pool.len().saturating_mul(mem::size_of::<String>())) > limit;
        if reset {
            pool = Spellings::default();
            directory.clear();
        }
        if directory.is_empty() {
            old = Previous::default();
        }
        let mut pass = Pass::new(&text, old, directory);
        pass.stats.resets = usize::from(reset);
        let mut state = State {
            scopes: vec![Scope::default()],
            ..State::default()
        };
        let f = &mut state.facts;
        f.names.index.reserve(pool.len());
        f.names.pool.reserve_exact(pool.len() + pool.len() / 32);
        for spelling in pool.iter() {
            f.names.intern(spelling);
        }
        let n = pass.old.decls.len();
        f.declarations = Rows::recycle(mem::take(&mut pass.old.decls));
        f.hypotheses = Rows::recycle(mem::take(&mut pass.old.hyps));
        f.labels.reserve_exact(pool.len() + pool.len() / 32);
        state.bindings.0.reserve_exact(pool.len() + pool.len() / 32);
        state.positions.reserve_exact(n + n / 32);
        let mut lex = Lexer::new(&text);
        let result = walk(file, &text, &mut lex, &mut state, |l, s, pos, barrier| {
            pass.edge(l, s, pos, barrier)
        });
        // A failed incremental attempt must not publish any partially moved facts.
        let fallback = result.is_err()
            || text.is_empty()
            || !state.facts.issues.is_empty()
            || state.facts.unavailable_calls.is_some();
        if !fallback {
            pass.seal(pass.last, &state);
        }
        state.facts.declarations.finish();
        state.facts.hypotheses.finish();
        drop(pass.old);
        drop(pass.directory);
        drop(pass.mapping);
        drop(mem::take(&mut state.bindings));
        drop(mem::take(&mut state.positions));
        if fallback {
            pass.stats.fallbacks = 1;
            pass.blocks.clear();
            state = State::default();
            state.facts = crate::analyze(file, &text)?;
        } else {
            state.facts.owners = lex.owners;
            matches(&mut state.facts);
        }
        let parsed = Instant::now();
        let f = &state.facts;
        let status = i32::from(!f.issues.is_empty());
        let report = (status == 0).then(|| review::review(f, targets));
        let reviewed = Instant::now();
        let bytes = output::report(file, f, report.as_ref());
        let emitted = Instant::now();
        if let Some(dst) = audit {
            if status == 0 && f.unavailable_calls.is_none() {
                *dst = Some(output::audit(f));
            }
        }
        drop(report);
        for d in f.declarations.iter() {
            pass.stats.total_frames += usize::from(d.contract.is_some());
            pass.stats.total_proofs += usize::from(d.proof.is_some());
        }
        let mut stats = pass.stats;
        if fallback {
            drop(state);
            drop(text);
            drop(pool);
        } else {
            stats.blocks = pass.blocks.len();
            let extra = Spellings::copy(&f.names.pool[pool.len()..]);
            let mut saved = freeze(&text, state, pass.blocks);
            saved.text = text;
            self.saved = saved;
            pool.append(extra);
            self.pool = pool;
        }
        let stages = [
            begin - start,
            parsed - begin,
            reviewed - parsed,
            emitted - reviewed,
            emitted.elapsed(),
        ];
        Ok((
            Run {
                bytes,
                status,
                stages,
            },
            stats,
        ))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn step(session: &mut Session, input: &str, targets: &[String]) -> Stats {
        let full = crate::analyze("file", input).unwrap();
        let status = i32::from(!full.issues.is_empty());
        let review = (status == 0).then(|| review::review(&full, targets));
        let report = output::report("file", &full, review.as_ref());
        let rows = (status == 0 && full.unavailable_calls.is_none()).then(|| output::audit(&full));
        let (result, stats, actual) = session.inspect("file", input.to_string(), targets).unwrap();
        assert_eq!((result.status, result.bytes), (status, report));
        assert_eq!(actual, rows);
        stats
    }

    // Ensure a genuine hit even in tiny fixtures with one protected block.
    const BODY: &str =
        "${ h $e T x $. $( leading\n  ~ a and ~ unresolved $) t $p T x $= ( a spare ) BB $. $}";

    #[test]
    fn relocate_calls_notes_and_hypotheses_with_only_one_prior() {
        let mut session = Session::default();
        let one = format!("a $a A $. spare $a T $. x0 $f T x $.\n{BODY}");
        let two = format!(
            "other $a B $.\na $a A $. spare $a T $. unrelated $f T y $.\nx0 $f T x $.\n{BODY}"
        );
        assert_eq!(step(&mut session, &one, &[]).hits, 0);
        for txt in [&two, &one, &two, &two] {
            let s = step(&mut session, txt, &["t".into()]);
            assert_eq!((s.proofs, s.hits), (1, 1));
        }
    }

    #[test]
    fn entering_floats_essentials_and_distinct_pairs_invalidate() {
        let mut session = Session::default();
        let body = " $( a very small block with a variable pair $) t $a T x y $.";
        for prefix in [
            "",
            "h $f T x $. ",
            "h $f T x $. j $f T y $. ",
            "h $f T x $. j $f T y $. $d x y $. ",
            "h $f T x $. j $f T y $. $d x y $. p $e T x $. ",
        ] {
            let changed = format!("{prefix}$c T $.{body}");
            let stats = step(&mut session, &changed, &[]);
            if !prefix.is_empty() {
                assert!(stats.scope_misses > 0);
            }
            assert_eq!(step(&mut session, &changed, &[]).hits, 1);
        }
    }

    #[test]
    fn removed_unused_name_and_duplicate_local_float_fail_closed() {
        let mut session = Session::default();
        let input = format!("a $a A $. spare $a T $. $c T $. {BODY}");
        step(&mut session, &input, &[]);
        let missing = step(&mut session, &input.replace("spare $a T $.", ""), &[]);
        assert_eq!((missing.name_misses, missing.fallbacks), (1, 1));
        assert_eq!(step(&mut session, &input, &[]).hits, 0);
        let local =
            " $c T $. ${ z $f T x $. $( a declaration with floating hypothesis $) t $a T x $. $}";
        step(&mut session, local, &[]);
        let duplicate = step(&mut session, &format!("z $a A $.{local}"), &[]);
        assert_eq!((duplicate.duplicate_misses, duplicate.fallbacks), (1, 1));
    }

    #[test]
    fn changed_binding_and_owner_are_observable() {
        let mut session = Session::default();
        let a = "a $a A $. $c T $. $( description of t with a long enough text $) t $p T $= a $.";
        step(&mut session, a, &[]);
        assert_eq!(
            step(&mut session, &a.replace("a $a A", "a $f A y"), &[]).name_misses,
            1
        );
        let input = format!("$( #*#* Mathbox for One #*#* $) {a}");
        step(&mut session, &input, &[]);
        assert_eq!(
            step(&mut session, &input.replace("One", "Two"), &[]).owner_misses,
            1
        );
    }

    #[test]
    fn delimiter_join_corrupt_source_and_recovery() {
        let mut session = Session::default();
        let input = " $( length over the anchor boundary with Ω and 林 $) a $a T $.";
        step(&mut session, input, &[]);
        assert_eq!(step(&mut session, &format!("{input}bad"), &[]).fallbacks, 1);
        assert_eq!(step(&mut session, input, &[]).hits, 0);
        let long = format!("{input} $c a $. $( unclosed");
        assert_eq!(step(&mut session, &long, &[]).fallbacks, 1);
        step(&mut session, input, &[]);
        assert!(session
            .inspect("file", format!("{input} $[ ghost.mm $]"), &[])
            .is_err());
        assert_eq!(step(&mut session, input, &[]).hits, 0);
        assert_eq!(
            step(&mut session, &format!("{input} t $p T $= ( a ) B $."), &[]).fallbacks,
            1
        );
        assert_eq!(step(&mut session, "", &[]).fallbacks, 1);
    }

    #[test]
    fn collisions_and_token_shifts_do_not_authorize_stale_blocks() {
        let mut session = Session::default();
        let comment = " $( The same title appears before every one of these assertions. $)";
        let a = format!("$c T $.{comment} a $a A $. $c K $.{comment} b $a B $.");
        step(&mut session, &a, &[]);
        assert_eq!(step(&mut session, &a, &[]).hits, 2);
        let b = a.replace("a $a A", "a $a B");
        assert_eq!(step(&mut session, &b, &[]).hits, 1);
        for i in 0..60 {
            let txt = format!("$c T $.{comment} a{i} $a A $. $c K $.{comment} b $a B $.");
            step(&mut session, &txt, &[]);
        }
    }

    #[test]
    fn row_gap_is_checked_independently_for_declarations_and_hypotheses() {
        let before = format!(
            "a $a A $. spare $a T $. $c T $. {BODY}{}",
            // Keep the unrelated dictionary reset threshold above 1,026 names.
            " ".repeat(40000)
        );
        for count in [512, 513] {
            for floats in [false, true] {
                let prefix: String = (0..count)
                    .map(|i| {
                        if floats {
                            format!("extra{i} $f T x{i} $. ")
                        } else {
                            format!("extra{i} $a T $. ")
                        }
                    })
                    .collect();
                let mut s = Session::default();
                step(&mut s, &before, &[]);
                let stats = step(&mut s, &format!("{prefix}{before}"), &[]);
                assert_eq!(stats.guards, 1);
                assert_eq!(
                    (stats.hits, stats.fallbacks),
                    (usize::from(count == 512), 0)
                );
                assert_eq!(step(&mut s, &before, &[]).proofs, 1);
            }
        }
    }

    #[test]
    fn root_bindings_survive_rotation_and_closed_names_stay_declared() {
        let mut s = Session::default();
        let local = " ${ x $f T v $. y $e T v $. $( long comment for reuse $) a $a T v $. $}";
        let text = format!("spare $a T $. r $e T u $. $c T $.{local} $c Z $. {BODY}");
        for ext in ["x", "y"] {
            step(&mut s, &text, &[]);
            assert_eq!(step(&mut s, &text, &[]).hits, 2);
            let missing = step(&mut s, &format!("{text} p $p T $= {ext} $."), &[]);
            assert_eq!((missing.hits, missing.fallbacks), (2, 1));
            assert_eq!(step(&mut s, &text, &[]).hits, 0);
            let duplicate = step(&mut s, &format!("{text} {ext} $a A $."), &[]);
            assert_eq!((duplicate.hits, duplicate.fallbacks), (2, 1));
        }
    }

    #[test]
    fn overlapping_read_windows_are_exact_in_both_directions() {
        let mut session = Session::default();
        for pos in [(2 << 20) - 3, (2 << 20) + 3] {
            let prefix = "a $a A $. spare $a T $.";
            let pad = " ".repeat(pos - prefix.len() - "$c T $.".len());
            let a = format!("{prefix}{pad}$c T $. {BODY}");
            let b = format!("$( 新注释\nmore $) {a}");
            step(&mut session, &a, &[]);
            assert_eq!(step(&mut session, &b, &[]).proofs, 1);
            assert_eq!(step(&mut session, &a, &[]).proofs, 1);
            let change = a.replace("unresolved", "unresolveX");
            assert_eq!(step(&mut session, &change, &[]).hits, 0);
            assert_eq!(step(&mut session, &change, &[]).hits, 1);
        }
    }

    #[test]
    fn excessive_displacement_and_oversize_blocks_reparse() {
        let mut s = Session::default();
        let before = format!("a $a A $. spare $a T $. $c T $. {BODY}");
        step(&mut s, &before, &[]);
        let shifted = format!("{}{before}", " ".repeat(65537));
        let stats = step(&mut s, &shifted, &[]);
        assert_eq!((stats.hits, stats.fallbacks), (0, 0));
        let large = before.replace("leading", &"z".repeat(1 << 20));
        step(&mut s, &large, &[]);
        assert_eq!(step(&mut s, &large, &[]).hits, 0);
        assert_eq!(step(&mut s, &before, &[]).hits, 0);
        assert!(s.saved.text.capacity() <= before.len() + 65536);
    }

    #[test]
    fn short_reads_newlines_invalid_utf8_and_late_io_failure() {
        use std::io::{self, Read};
        struct Broken;
        impl Read for Broken {
            fn read(&mut self, _: &mut [u8]) -> io::Result<usize> {
                Err(io::Error::other("test read failure"))
            }
        }
        let mut s = Session::default();
        let text = format!("a $a A $. spare $a T $. $c T $. {BODY}");
        step(&mut s, &text, &[]);
        let raw = format!("{}\r\n{}\r", " ".repeat((2 << 20) - 1), text);
        let normalized = raw.replace("\r\n", "\n").replace('\r', "\n");
        let (r, stats) = s.request("file", raw.as_bytes(), 1, &[], None).unwrap();
        assert_eq!(stats.hits, 0);
        assert_eq!(s.saved.text, normalized);
        assert_eq!(
            r.bytes,
            Session::default()
                .inspect("file", normalized, &[])
                .unwrap()
                .0
                .bytes
        );
        let bytes = vec![b' '; 4 << 20];
        assert!(s
            .request("file", bytes.as_slice().chain(Broken), 0, &[], None)
            .is_err());
        assert!(s.saved.text.is_empty() && s.pool.len() == 0);
        assert_eq!(step(&mut s, &text, &[]).hits, 0);
        assert!(s.request("file", &[0xff][..], 1, &[], None).is_err());
        assert_eq!(step(&mut s, &text, &[]).hits, 0);
    }

    #[test]
    fn spelling_pool_handles_unicode_empty_names_and_major_replacement() {
        let mut s = Session::default();
        let long = format!("a $a T {} $.", "林".repeat(5000));
        step(&mut s, &long, &[]);
        let tiny = "$c Ω $. a $a Ω $.";
        assert_eq!(step(&mut s, tiny, &[]).resets, 1);
        assert_eq!(s.pool.iter().collect::<Vec<_>>(), ["Ω", "", "a"]);
        step(&mut s, "$c Ω 林 $. a $a 林 $.", &[]);
        assert_eq!(s.pool.iter().collect::<Vec<_>>(), ["Ω", "", "a", "林"]);
    }
}

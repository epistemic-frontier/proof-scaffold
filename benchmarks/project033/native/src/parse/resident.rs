//! A single writer retains just the previous accepted revision. All borrowed
//! strings are rebound before review. No row number is a cross-revision identity.
use super::{matches, walk, Lexer, Scope, State};
use crate::{output, review, Declaration, Hypothesis, Note, Row, Run, Symbol};
use std::collections::{HashMap, HashSet};
use std::mem;
use std::ops::Range;
use std::path::Path;
use std::time::Instant;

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
    // External written names, including unused compressed slots. Some(row) is
    // an assertion, None an active hypothesis. A missing binding rejects reuse.
    reads: Vec<(Symbol, Option<Row>)>,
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
            let binding = f.labels.get(&name).copied();
            if binding.is_some_and(|id| id >= start.d) {
                continue;
            }
            reads.push((name, binding.filter(|&id| f.declarations[id].kind != "$e")));
        }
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
    notes: Vec<Range<usize>>,
    hyps: Vec<Hypothesis>,
    root: Scope,
    owners: Vec<String>,
}

#[derive(Default)]
pub struct Session {
    // A bounded dictionary shared by the current pair of revisions. The
    // interner is rebuilt with these exact spellings, in the same order.
    pool: Vec<String>,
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

// The cheap prefix lookup can miss or collide. It never authorizes a hit.
struct Pass<'a> {
    text: &'a str,
    old: Previous,
    directory: HashMap<[u8; PREFIX], Vec<usize>>,
    mapping: Rebase,
    pending: Mark,
    last: Mark,
    blocks: Vec<Block>,
    stats: Stats,
}

impl<'a> Pass<'a> {
    fn new(text: &'a str, old: Previous) -> Self {
        let mut directory = HashMap::new();
        for (i, b) in old.blocks.iter().enumerate() {
            let start = b.as_ref().unwrap().start.byte;
            let key: [u8; PREFIX] = old.text.as_bytes()[start..start + PREFIX]
                .try_into()
                .unwrap();
            directory.entry(key).or_insert_with(Vec::new).push(i);
        }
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
        while let Some(key) = self.text.as_bytes().get(here.byte..here.byte + PREFIX) {
            let Some(candidates) = self.directory.get_mut(key) else {
                break;
            };
            let tail = &self.text[here.byte..];
            // Repeated headings are common. Bound futile comparisons on edited
            // text. Candidates are in source order, consumed at most once.
            let Some((slot, &idx)) = candidates.iter().take(8).enumerate().find(|&(_, &idx)| {
                let b = self.old.blocks[idx].as_ref().unwrap();
                let prior = &self.old.text[b.start.byte..b.end.byte];
                tail.starts_with(prior)
                    && !tail[prior.len()..].starts_with(|c: char| !c.is_whitespace())
            }) else {
                break;
            };
            let b = self.old.blocks[idx].as_ref().unwrap();
            if !b.valid(&self.old, lex, s, &mut self.mapping, &mut self.stats) {
                break;
            }
            candidates.remove(slot);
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
        for &i in &old.root.hypotheses[..a.roots] {
            let h = &old.hyps[i];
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
            match (prior, s.active.get(&symbol)) {
                (Some(i), Some(Some(j))) => map.calls[i] = *j,
                (None, Some(None)) => (),
                _ => {
                    stats.name_misses += 1;
                    return false;
                }
            }
        }
        if old.decls[a.d..z.d]
            .iter()
            .any(|d| s.declared.contains(&d.label))
            || old.hyps[a.h..z.h]
                .iter()
                .any(|h| h.kind == "$f" && s.declared.contains(&h.label))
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
        for h in &mut old.hyps[a.h..z.h] {
            if h.kind == "$f" {
                s.declared.insert(h.label);
            }
            f.hypotheses.push(mem::take(h));
        }
        let row = |i: Row| {
            if i >= a.d {
                here.d + (i - a.d)
            } else {
                map.calls[i]
            }
        };
        for i in a.d..z.d {
            let mut d = mem::take(&mut old.decls[i]);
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
                s.active.insert(d.label, Some(f.declarations.len()));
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
                let offset = here.byte + (span.start - a.byte);
                Note {
                    line: here.line + (d.note.line - a.line),
                    text: &text[offset..offset + span.len()],
                }
            };
            s.declared.insert(d.label);
            f.labels.insert(d.label, f.declarations.len());
            s.positions.push(usize::MAX);
            f.declarations.push(Declaration { note, ..d });
        }
        for (_, dst) in &mut self.reads {
            *dst = dst.map(row);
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

// Move vectors into the next generation. Never store references to an old
// input buffer. Keep the old allocation only until the last lookup completes.
fn freeze(text: &str, state: State<'_>, blocks: Vec<Block>) -> Previous {
    let f = state.facts;
    let mut notes = Vec::with_capacity(f.declarations.len());
    let decls = f
        .declarations
        .into_iter()
        .map(|d| {
            let start = if d.note.line == 0 {
                0
            } else {
                d.note.text.as_ptr() as usize - text.as_ptr() as usize
            };
            notes.push(start..start + d.note.text.len());
            let note = Note {
                line: d.note.line,
                text: "",
            };
            Declaration { note, ..d }
        })
        .collect();
    Previous {
        text: String::new(),
        blocks: blocks.into_iter().map(Some).collect(),
        decls,
        notes,
        hyps: f.hypotheses,
        root: state.scopes.into_iter().next().unwrap(),
        owners: f.owners,
    }
}

impl Session {
    /// Read a new revision. No path or mtime shortcut, and no cached reports.
    pub fn lint(&mut self, path: &Path, targets: &[String]) -> Result<(Run, Stats), String> {
        let start = Instant::now();
        let path = path.canonicalize().map_err(|e| e.to_string())?;
        let file = path.to_str().ok_or("non-UTF-8 path")?;
        let mut text = std::fs::read_to_string(&path).map_err(|e| e.to_string())?;
        if text.contains('\r') {
            text = text.replace("\r\n", "\n").replace('\r', "\n");
        }
        let loaded = Instant::now();
        let (mut run, stats) = self.process(file, text, targets, None)?;
        run.stages[0] = loaded - start;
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
        let (run, stats) = self.process(file, text, targets, Some(&mut audit))?;
        Ok((run, stats, audit))
    }

    fn process(
        &mut self,
        file: &str,
        text: String,
        targets: &[String],
        audit: Option<&mut Option<String>>,
    ) -> Result<(Run, Stats), String> {
        let begin = Instant::now();
        if text.len() > u32::MAX as usize {
            return Err("input exceeds 32-bit local symbol bound".into());
        }
        // Bound historical spellings, including deleted long tokens. Reset the
        // entire generation before any symbol could exceed the u32 interner.
        let limit = text.len().max(4096);
        let reset = self.pool.len().saturating_add(text.len()) > u32::MAX as usize
            || self
                .pool
                .iter()
                .map(|v| v.len() + mem::size_of::<String>())
                .sum::<usize>()
                > limit;
        if reset {
            *self = Self::default();
        }
        let mut pass = Pass::new(&text, mem::take(&mut self.saved));
        pass.stats.resets = usize::from(reset);
        let mut state = State {
            scopes: vec![Scope::default()],
            ..State::default()
        };
        let f = &mut state.facts;
        f.names.index.reserve(self.pool.len());
        f.names.pool.reserve(self.pool.len());
        for spelling in &self.pool {
            f.names.intern(spelling);
        }
        let n = pass.old.decls.len();
        f.declarations.reserve(n);
        f.hypotheses.reserve(pass.old.hyps.len());
        f.labels.reserve(n);
        state.active.reserve(n);
        state.declared.reserve(n);
        state.positions.reserve(n);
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
        drop(pass.old);
        drop(pass.directory);
        drop(pass.mapping);
        if fallback {
            pass.stats.fallbacks = 1;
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
        for d in &f.declarations {
            pass.stats.total_frames += usize::from(d.contract.is_some());
            pass.stats.total_proofs += usize::from(d.proof.is_some());
        }
        let mut stats = pass.stats;
        if fallback {
            drop(state);
            drop(text);
            self.pool = vec![];
        } else {
            stats.blocks = pass.blocks.len();
            let extra: Vec<_> = f.names.pool[self.pool.len()..]
                .iter()
                .map(|s| s.to_string())
                .collect();
            let mut saved = freeze(&text, state, pass.blocks);
            saved.text = text;
            self.saved = saved;
            self.pool.extend(extra);
        }
        let stages = [
            std::time::Duration::ZERO,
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
}

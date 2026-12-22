//! Rule decisions use only the local snapshot. Never validate proofs or persist reports.
use crate::{Row, Snapshot, Symbol};
use std::collections::HashSet;

#[derive(Clone, Copy)]
pub enum Site {
    Local(Row),
    Constant(Symbol, usize),
}

pub struct Finding {
    pub label: Row,
    pub line: usize,
    pub code: &'static str,
    pub message: String,
    pub related: Option<Site>,
}

pub struct Target {
    pub row: Row,
    pub proofs: usize,
    pub axioms: usize,
    pub additional: usize,
}

#[derive(Default)]
pub struct Report {
    pub findings: Vec<Finding>,
    pub skipped: Vec<(&'static str, String)>,
    pub theorems: usize,
    pub targets: Vec<Target>,
    pub incoming: Vec<Vec<(Row, usize)>>,
}

impl Report {
    fn emit(
        &mut self,
        label: Row,
        line: usize,
        code: &'static str,
        message: impl Into<String>,
        related: Option<Site>,
    ) {
        self.findings.push(Finding {
            label,
            line,
            code,
            message: message.into(),
            related,
        });
    }
}

fn description(f: &Snapshot<'_>, i: Row, r: &mut Report) {
    let d = &f.declarations[i];
    let mut words = d.note.words().peekable();
    let first = words.peek().map_or("", |v| v.1);
    if matches!(first, "" | "$j" | "$t")
        || ["####", "#*#*", "=-=-", "-.-."]
            .iter()
            .any(|p| first.starts_with(p))
    {
        r.emit(i, d.line, "RV001", "No leading description", None);
        return;
    }
    let mut opening = None;
    while let Some((line, w)) = words.next() {
        if w.bytes().filter(|&c| c == b'`').count() % 2 == 1 {
            opening = if opening.is_some() { None } else { Some(line) };
        }
        if opening.is_some() || !w.starts_with('~') || w.starts_with("~~") {
            continue;
        }
        let target = if w.len() == 1 {
            words.peek().map_or("", |v| v.1)
        } else {
            &w[1..]
        };
        if target.is_empty() {
            r.emit(i, line, "RV003", "Missing ~ target", None);
        } else if !target.starts_with("mm")
            && target
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || b"_.-".contains(&b))
            && f.assertion(target).is_none()
        {
            r.emit(
                i,
                line,
                "RV003",
                format!("Unresolved description reference ~ {target}"),
                None,
            );
        }
    }
    if let Some(line) = opening {
        r.emit(i, line, "RV002", "Unpaired math backtick", None);
    }
}

struct Ops {
    left: Symbol,
    right: Symbol,
    proves: Symbol,
    arrow: Symbol,
    and: Symbol,
}

impl Ops {
    fn new(f: &Snapshot<'_>) -> Option<Self> {
        let n = &f.names;
        Some(Self {
            left: n.get("(")?,
            right: n.get(")")?,
            proves: n.get("|-")?,
            arrow: n.get("->")?,
            and: n.get("/\\")?,
        })
    }

    fn binary<'a>(&self, expr: &'a [Symbol], op: Symbol) -> Option<(&'a [Symbol], &'a [Symbol])> {
        if expr.first() != Some(&self.left) || expr.last() != Some(&self.right) {
            return None;
        }
        let inner = &expr[1..expr.len() - 1];
        let mut depth = 0i64;
        let mut split = None;
        for (i, &t) in inner.iter().enumerate() {
            if t == self.left {
                depth += 1;
            } else if t == self.right {
                depth -= 1;
                if depth < 0 {
                    return None;
                }
            } else if depth == 0 && t == op && split.replace(i).is_some() {
                return None;
            }
        }
        let i = split?;
        if depth != 0 || i == 0 || i + 1 == inner.len() {
            return None;
        }
        Some((&inner[..i], &inner[i + 1..]))
    }

    fn grouped(&self, f: &Snapshot<'_>, i: Row) -> bool {
        let d = &f.declarations[i];
        let expr = &d.formula;
        if expr.first() != Some(&self.proves) || !expr.contains(&self.and) {
            return false;
        }
        let Some((p, rhs)) = self.binary(&expr[1..], self.arrow) else {
            return false;
        };
        let Some((ab, _)) = self.binary(rhs, self.arrow) else {
            return false;
        };
        self.binary(ab, self.and).is_some()
            && d.contract.as_ref().unwrap().hypotheses.iter().any(|&h| {
                let hyp = &f.hypotheses[h];
                hyp.kind == "$e"
                    && hyp.formula.first() == Some(&self.proves)
                    && self
                        .binary(&hyp.formula[1..], self.arrow)
                        .is_some_and(|(lhs, _)| lhs == p)
            })
    }
}

fn outside(f: &Snapshot<'_>, targets: &[String], r: &mut Report) {
    let mut requested = HashSet::new();
    let mut roots = vec![];
    let mut missing = vec![];
    for target in targets {
        if !requested.insert(target) {
            continue;
        }
        if let Some(row) = f
            .assertion(target)
            .filter(|&i| f.declarations[i].proof.is_some())
        {
            roots.push(row);
        } else {
            missing.push(target.as_str());
        }
    }
    if !missing.is_empty() {
        r.skipped.push((
            "RV008",
            format!("Expected local $p targets: {}", missing.join(", ")),
        ));
        return;
    }
    let mut used = HashSet::new();
    for row in roots {
        let mut pending = vec![row];
        let mut reached = HashSet::new();
        let mut proofs = 0;
        let previous = used.len();
        while let Some(id) = pending.pop() {
            if !reached.insert(id) {
                continue;
            }
            used.insert(id);
            if let Some(proof) = &f.declarations[id].proof {
                proofs += 1;
                pending.extend(proof.calls.iter().map(|p| p.0));
            }
        }
        r.targets.push(Target {
            row,
            proofs,
            axioms: reached.len() - proofs,
            additional: used.len() - previous,
        });
    }
    for (i, d) in f.declarations.iter().enumerate() {
        if d.kind != "$e" && !used.contains(&i) {
            let calls = &r.incoming[i];
            let related = (calls.len() == 1).then(|| Site::Local(calls[0].0));
            r.emit(
                i,
                d.line,
                "RV008",
                format!(
                    "Outside selected proof closures. Direct local callers: {}",
                    calls.len()
                ),
                related,
            );
        }
    }
}

pub fn review(f: &Snapshot<'_>, targets: &[String]) -> Report {
    let mut r = Report::default();
    let ops = Ops::new(f);
    let calls = f.unavailable_calls.is_none();
    // For RV005 it suffices to distinguish zero, one and more than one caller.
    let mut sole = vec![None; f.declarations.len()];
    if let Some(why) = &f.unavailable_calls {
        r.skipped.push(("RV005", why.clone()));
        r.skipped.push(("RV006", why.clone()));
        if !targets.is_empty() {
            r.skipped.push(("RV008", why.clone()));
        }
    } else {
        if !targets.is_empty() {
            r.incoming.resize_with(f.declarations.len(), Vec::new);
        }
        for (i, d) in f.declarations.iter().enumerate() {
            if let Some(p) = &d.proof {
                for &(to, count) in &p.calls {
                    sole[to] = Some(if sole[to].is_none() {
                        Some((i, count))
                    } else {
                        None
                    });
                    if !targets.is_empty() {
                        r.incoming[to].push((i, count));
                    }
                }
            }
        }
    }
    for (i, d) in f.declarations.iter().enumerate() {
        if d.kind != "$e" {
            description(f, i, &mut r);
        }
        let here = d.owner.map(|o| &f.owners[o]);
        if let Some(proof) = &d.proof {
            r.theorems += 1;
            if let Some(prev) = d.earlier {
                let mut msg = format!("Same literal theorem frame as {}", f.name(prev));
                if let (Some(a), Some(o)) = (here, f.declarations[prev].owner) {
                    let b = &f.owners[o];
                    if a != b {
                        msg += &format!(
                            " in {b}'s mathbox. Reusing it here would cross a mathbox boundary."
                        );
                    }
                }
                r.emit(i, d.line, "RV004", msg, Some(Site::Local(prev)));
            }
            if let Some(Some((caller, count))) = sole[i] {
                if ops.as_ref().is_some_and(|op| op.grouped(f, i)) {
                    let name = f.name(caller);
                    let unit = if count == 1 { "call" } else { "calls" };
                    r.emit(i,d.line,"RV005",format!("Nested implication with a conjunctive input. Sole local caller {name} ({count} {unit}). Check whether separate $e premises fit that caller."),Some(Site::Local(caller)));
                }
            }
            if let Some(here) = here.filter(|_| calls) {
                for &(to, _) in &proof.calls {
                    if let Some(origin) = f.declarations[to]
                        .owner
                        .map(|x| &f.owners[x])
                        .filter(|&o| o != here)
                    {
                        r.emit(
                            i,
                            d.line,
                            "RV006",
                            format!("Proof in {here} uses {} from {origin}", f.name(to)),
                            Some(Site::Local(to)),
                        );
                    }
                }
            }
        }
        if let Some(here) = here {
            let mut seen = HashSet::new();
            for &t in &d.formula {
                if let Some(&(owner, line)) = f.constants.get(&t) {
                    let origin = &f.owners[owner];
                    if origin != here && seen.insert(t) {
                        r.emit(
                            i,
                            d.line,
                            "RV007",
                            format!(
                                "{} in {here} contains {}, declared by $c in {origin}",
                                d.kind,
                                f.names.text(t)
                            ),
                            Some(Site::Constant(t, line)),
                        );
                    }
                }
            }
        }
    }
    if calls && !targets.is_empty() {
        outside(f, targets, &mut r);
    }
    r.findings
        .sort_by_key(|x| (x.line, f.name(x.label), x.code));
    r
}

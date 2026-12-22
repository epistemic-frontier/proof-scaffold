//! Local checks over one frozen R22 stream while the R23 frame is active.
//! A complete run may export the same P rows as the review fact audit.
use super::*;
use crate::evaluate::{self, Context, Fault, Words};
use crate::frontend::{Event, Span, Token};
use crate::operations::{walk, Invalid, Op};
use crate::output::{list, string};
use std::fmt::Write;

#[derive(Default)]
pub struct Report {
    // Proofs, named operations, assertion calls, saves, recalls, max stack, peak live saves.
    pub counts: [u64; 7],
    pub projection: String,
}

#[derive(Debug)]
pub struct Rejection {
    pub code: &'static str,
    pub target: String,
    pub offset: usize,
    pub rule: String,
    pub expected: Vec<String>,
    pub actual: Vec<String>,
    pub file: usize,
    pub site: Span,
}

pub struct Replay {
    input: Native,
    audit: bool,
    report: Report,
    rejected: Option<Rejection>,
    positions: Vec<usize>,
}

impl Context for Fold {
    fn variable(&self, id: u32) -> bool {
        self.image.symbols[id as usize].kind == VAR
    }
    fn allowed(&self, a: u32, b: u32) -> bool {
        self.groups.iter().any(|g| g.contains(&a) && g.contains(&b))
    }
    fn compare(&self, a: u32, b: u32) -> std::cmp::Ordering {
        self.image.symbols[a as usize]
            .key()
            .cmp(&self.image.symbols[b as usize].key())
    }
}

struct Stop(usize, u32, Fault);

impl From<Invalid> for Stop {
    fn from(e: Invalid) -> Self {
        Self(e.offset, NONE, (e.reason, vec![], vec![]))
    }
}

fn location(body: &[Token<'_>], mut offset: usize, statement: Span) -> Span {
    let proof = &body[body.iter().position(|w| w.text == "$=").unwrap() + 1..];
    if proof[0].text != "(" {
        return proof.get(offset).map_or(statement, |w| w.site);
    }
    for token in &proof[proof.iter().position(|w| w.text == ")").unwrap() + 1..] {
        if offset < token.text.len() {
            let start = token.site.start + offset as u32;
            return Span {
                start,
                end: start + 1,
                line: token.site.line,
            };
        }
        offset -= token.text.len();
    }
    statement
}

impl Replay {
    pub fn new(audit: bool) -> Result<Self, String> {
        Ok(Self {
            input: Native::new("book".into(), 1)?,
            audit,
            report: Report::default(),
            rejected: None,
            positions: Vec::new(),
        })
    }
    pub fn event(&mut self, file: usize, event: Event<'_>) {
        if self.rejected.is_some() {
            return;
        }
        let target = match &event {
            Event::Statement { op, site, body, .. } if op.text == "$p" => Some((*site, *body)),
            _ => None,
        };
        self.input.event(file, event);
        if let (Some((site, body)), Some(fold)) = (target, self.input.active()) {
            if let Err(Stop(offset, rule, (code, expected, actual))) =
                replay(fold, &mut self.report, self.audit, &mut self.positions)
            {
                let im = &fold.image;
                let target = im.rows.last().unwrap()[2];
                let name = |id: u32| im.symbols[id as usize].name.clone();
                self.rejected = Some(Rejection {
                    target: name(target),
                    code,
                    offset,
                    rule: name(if rule == NONE { target } else { rule }),
                    expected: expected.into_iter().map(name).collect(),
                    actual: actual.into_iter().map(name).collect(),
                    file,
                    site: location(body, offset, site),
                });
            }
        }
    }
    pub fn finish(self) -> Result<Result<Report, Box<Rejection>>, String> {
        if let Some(e) = self.rejected {
            return Ok(Err(Box::new(e)));
        }
        self.input.finish()?;
        Ok(Ok(self.report))
    }
}

fn replay(
    fold: &Fold,
    out: &mut Report,
    audit: bool,
    positions: &mut Vec<usize>,
) -> Result<(), Stop> {
    let im = &fold.image;
    let r = im.rows.last().unwrap();
    let refs = &im.words[r[9] as usize..r[10] as usize];
    let mandatory = &im.words[r[10] as usize..r[11] as usize];
    let code = std::str::from_utf8(&im.text[r[13] as usize..r[14] as usize]).unwrap();
    let packed = !code.is_empty();
    let prefix = if packed { mandatory.len() } else { 0 };
    let mut stack: Vec<Words> = Vec::new();
    let mut saved: Vec<Words> = Vec::new();
    let mut calls: Vec<(u32, usize)> = Vec::new();
    if audit {
        positions.resize(im.symbols.len(), usize::MAX);
    }
    let counts = &mut out.counts;
    let chunks = [code];
    walk::<Stop>(
        packed.then_some(&chunks[..]),
        prefix + refs.len(),
        |offset, op| {
            match op {
                Op::Save => {
                    let top = stack
                        .last()
                        .ok_or_else(|| Stop(offset, NONE, ("empty_save", vec![], vec![])))?;
                    saved.push(top.clone());
                    counts[3] += 1;
                    counts[6] = counts[6].max(saved.len() as u64);
                }
                Op::Recall(i) => {
                    stack.push(saved[i].clone());
                    counts[4] += 1;
                }
                Op::Named(i) => {
                    counts[1] += 1;
                    let row = if i < prefix {
                        mandatory[i]
                    } else {
                        im.symbols[refs[i - prefix] as usize].definition
                    } as usize;
                    let rule = &im.rows[row];
                    let id = rule[2];
                    if matches!(rule[1], F | E) {
                        stack.push(im.formula(row).to_vec());
                    } else {
                        let hyps = &im.words[rule[10] as usize..rule[11] as usize];
                        let pairs = im.words[rule[11] as usize..rule[12] as usize]
                            .chunks_exact(2)
                            .map(|p| (p[0], p[1]));
                        evaluate::apply(
                            &mut stack,
                            hyps.len(),
                            |j| {
                                let h = hyps[j] as usize;
                                (im.rows[h][1] == F, im.formula(h))
                            },
                            im.formula(row),
                            pairs,
                            fold,
                        )
                        .map_err(|e| Stop(offset, id, e))?;
                        counts[2] += 1;
                        if audit {
                            let pos = &mut positions[id as usize];
                            if *pos < calls.len() && calls[*pos].0 == id {
                                calls[*pos].1 += 1
                            } else {
                                *pos = calls.len();
                                calls.push((id, 1))
                            }
                        }
                    }
                }
            }
            counts[5] = counts[5].max(stack.len() as u64);
            Ok(())
        },
    )?;
    let end = if packed { code.len() } else { refs.len() };
    evaluate::finish(&stack, im.formula(im.rows.len() - 1)).map_err(|e| Stop(end, r[2], e))?;
    counts[0] += 1;
    if audit {
        let s = &mut out.projection;
        let name = |s: &mut String, id: u32| string(s, &im.symbols[id as usize].name);
        s.push_str("[\"P\", ");
        name(s, r[2]);
        write!(s, ", {packed}, ").unwrap();
        list(s, refs, |s, &id| name(s, id));
        s.push_str(", ");
        list(s, calls, |s, (id, n)| {
            s.push('[');
            name(s, id);
            write!(s, ", {n}]").unwrap();
        });
        s.push_str("]\n");
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    fn run(proof: &str) -> Result<Report, Box<Rejection>> {
        let mut r = Replay::new(true).unwrap();
        let data=format!("$c T $. a $a T $. ${{ x $e T $. y $e T $. join $a T $. $}} spare $a T $. p $p T $= {proof} $.");
        crate::frontend::single(&data, |i, e| r.event(i, e)).unwrap();
        r.finish().unwrap()
    }
    #[test]
    fn saved_values_do_not_add_calls() {
        let r = run("( a join spare ) AZDB").unwrap();
        assert_eq!(r.counts, [1, 2, 2, 1, 1, 2, 1]);
        assert_eq!(
            r.projection,
            "[\"P\", \"p\", true, [\"a\", \"join\", \"spare\"], [[\"a\", 1], [\"join\", 1]]]\n"
        );
        assert_eq!(run("a a join").unwrap().counts, [1, 3, 3, 0, 0, 2, 0]);
        assert_eq!(run("( a join ) AZD").err().unwrap().offset, 2);
        assert_eq!(run("( a join ) AB").err().unwrap().code, "stack_underflow");
    }
}

//! Detached, bounded replay of one private ordinary edit window. The host
//! owns version tests, eligible checkpoints, graph checks and all commits.
use crate::evaluate::{self, DvSpec, Rule, Words};
use crate::operations::{walk, Invalid, Op};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use std::collections::{HashMap, HashSet};

type Point = (usize, Vec<Words>, bool);
type Diagnostic = (&'static str, usize, Words, Words);
type Outcome = (&'static str, usize, Option<Diagnostic>, Vec<Point>);
type Holes = HashMap<usize, Option<Words>>;

enum Halt {
    Fault(Diagnostic),
    Converged(usize),
}

impl From<Invalid> for Halt {
    fn from(e: Invalid) -> Self {
        Self::Fault((e.reason, e.offset, vec![], vec![]))
    }
}

#[pyclass(frozen)]
pub(super) struct EditMachine {
    hyps: Vec<Option<Words>>,
    rules: Vec<Option<Rule>>,
    dv: Option<DvSpec>,
    goal: Words,
    constants: HashSet<u32>,
    typed: HashSet<u32>,
}

#[pymethods]
impl EditMachine {
    #[new]
    fn new(
        hyps: Vec<Option<Words>>,
        rules: Vec<Option<Rule>>,
        goal: Words,
        constants: HashSet<u32>,
        typed: HashSet<u32>,
        dv: Option<DvSpec>,
    ) -> PyResult<Self> {
        evaluate::validate(&hyps, &rules, &dv).map_err(PyValueError::new_err)?;
        Ok(Self {
            hyps,
            rules,
            dv,
            goal,
            constants,
            typed,
        })
    }

    fn run(
        &self,
        py: Python<'_>,
        initial: Point,
        total: usize,
        window: (Words, Holes),
        suffix: Vec<Point>,
        record: bool,
    ) -> PyResult<Outcome> {
        let (steps, holes) = window;
        let (start, mut stack, mut open) = initial;
        if start > total || steps.len() > total - start || holes.keys().any(|&i| i >= steps.len()) {
            return Err(PyValueError::new_err("invalid proof window"));
        }
        let end = start + steps.len();
        Ok(py.detach(move || {
            let mut points = Vec::new();
            let mut previous = suffix.into_iter().peekable();
            let stopped = walk::<Halt>(None, steps.len(), |i, op| {
                let Op::Named(slot) = op else {
                    unreachable!("ordinary edit")
                };
                let pos = start + i;
                if let Some(hole) = holes.get(&i) {
                    open = true;
                    let Some(expr) = hole else {
                        return Err(Halt::Fault(("unresolved_hole", pos, vec![], vec![])));
                    };
                    if expr.is_empty()
                        || !self.constants.contains(&expr[0])
                        || expr
                            .iter()
                            .any(|t| !self.constants.contains(t) && !self.typed.contains(t))
                    {
                        return Err(Halt::Fault(("invalid_hole_formula", pos, vec![], vec![])));
                    }
                    stack.push(expr.clone());
                } else {
                    evaluate::step(
                        &mut stack,
                        steps[slot] as usize,
                        &self.hyps,
                        &self.rules,
                        &self.dv,
                    )
                    .map_err(|(code, want, got)| Halt::Fault((code, pos, want, got)))?;
                }
                let next = pos + 1;
                let old = previous.next_if(|p| p.0 == next);
                if record && (next.is_multiple_of(64) || next == total || old.is_some()) {
                    if next < total && old.is_some_and(|(_, s, b)| s == stack && b == open) {
                        return Err(Halt::Converged(next));
                    }
                    points.push((next, stack.clone(), open));
                }
                Ok(())
            });
            match stopped {
                Err(Halt::Fault(f)) => {
                    let status = if f.0 == "unresolved_hole" {
                        "open"
                    } else {
                        "rejected"
                    };
                    (status, f.1 + 1 - start, Some(f), points)
                }
                Err(Halt::Converged(next)) => ("converged", next - start, None, points),
                Ok(()) if end < total => {
                    if record && end != start && !end.is_multiple_of(64) {
                        points.push((end, stack, open));
                    }
                    ("budget", end - start, None, points)
                }
                Ok(()) => match evaluate::finish(&stack, &self.goal) {
                    Err((code, want, got)) => (
                        "rejected",
                        end - start,
                        Some((code, total, want, got)),
                        points,
                    ),
                    Ok(()) => (
                        if open { "open" } else { "accepted_locally" },
                        end - start,
                        None,
                        points,
                    ),
                },
            }
        }))
    }
}

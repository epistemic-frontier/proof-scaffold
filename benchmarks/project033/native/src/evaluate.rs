//! Integer formula execution for the packed Project 030 checker and R25.
//! All IDs and operands refer to a single frozen environment.
use std::cmp::Ordering;
use std::collections::{HashMap, HashSet};

pub type Words = Vec<u32>;
pub type Rule = (Vec<(bool, Words)>, Words);
pub type Fault = (&'static str, Words, Words);
pub type DvSpec = (
    HashSet<u32>,
    HashSet<(u32, u32)>,
    HashMap<usize, Vec<(usize, usize)>>,
);

pub trait Context {
    fn variable(&self, id: u32) -> bool;
    fn allowed(&self, a: u32, b: u32) -> bool;
    // Python assigns live symbols in lexical order. Native input uses source order.
    fn compare(&self, a: u32, b: u32) -> Ordering {
        a.cmp(&b)
    }
}

impl Context for Option<DvSpec> {
    fn variable(&self, id: u32) -> bool {
        self.as_ref().is_some_and(|d| d.0.contains(&id))
    }
    fn allowed(&self, a: u32, b: u32) -> bool {
        self.as_ref()
            .is_some_and(|d| d.1.contains(&(a.min(b), a.max(b))))
    }
}

/// Consume one ordered frame. On failure the operand stack is unchanged.
/// A hypothesis accessor lets native units borrow their flat formula pool.
pub fn apply<'a>(
    stack: &mut Vec<Words>,
    arity: usize,
    hyp: impl Fn(usize) -> (bool, &'a [u32]),
    conclusion: &[u32],
    pairs: impl Iterator<Item = (u32, u32)>,
    context: &impl Context,
) -> Result<(), Fault> {
    let Some(base) = stack.len().checked_sub(arity) else {
        return Err(("stack_underflow", vec![], vec![]));
    };
    let operands = &stack[base..];
    let mut bindings = Vec::with_capacity(arity);
    for (i, actual) in operands.iter().enumerate() {
        let (floating, formal) = hyp(i);
        if floating {
            let [tc, var] = formal else {
                return Err(("invalid_frame", vec![], vec![]));
            };
            if actual.first() != Some(tc) {
                return Err((
                    "floating_type",
                    vec![*tc],
                    actual.iter().take(1).copied().collect(),
                ));
            }
            bindings.push((*var, &actual[1..]));
        }
    }
    let binding = |id| bindings.iter().find_map(|&(k, v)| (k == id).then_some(v));
    let subst = |expr: &[u32]| {
        let mut result = Vec::with_capacity(expr.len());
        for &t in expr {
            if let Some(value) = binding(t) {
                result.extend_from_slice(value)
            } else {
                result.push(t)
            }
        }
        result
    };
    for (i, actual) in operands.iter().enumerate() {
        let (floating, formal) = hyp(i);
        if !floating {
            let expected = subst(formal);
            if expected != *actual {
                return Err(("essential_mismatch", expected, actual.clone()));
            }
        }
    }
    let variables = |name| {
        let subst = binding(name).ok_or(("invalid_frame", vec![name], vec![]))?;
        let mut ids: Vec<_> = subst
            .iter()
            .copied()
            .filter(|&t| context.variable(t))
            .collect();
        ids.sort_unstable_by(|&a, &b| context.compare(a, b));
        ids.dedup();
        Ok::<_, Fault>(ids)
    };
    for (x, y) in pairs {
        let right = variables(y)?;
        for a in variables(x)? {
            for &b in &right {
                if a == b || !context.allowed(a, b) {
                    return Err(("disjoint_violation", vec![x, y], vec![a, b]));
                }
            }
        }
    }
    let result = subst(conclusion);
    stack.truncate(base);
    stack.push(result);
    Ok(())
}

pub fn validate(
    hypotheses: &[Option<Words>],
    rules: &[Option<Rule>],
    dv: &Option<DvSpec>,
) -> Result<(), &'static str> {
    if hypotheses.len() != rules.len()
        || rules
            .iter()
            .flatten()
            .flat_map(|r| &r.0)
            .any(|(f, v)| *f && v.len() != 2)
    {
        return Err("invalid packed replay inputs");
    }
    if let Some((_, active, pairs)) = dv {
        if active.iter().any(|(x, y)| x >= y) {
            return Err("invalid active DV pair");
        }
        for (id, slots) in pairs {
            let Some(Some((hyps, _))) = rules.get(*id) else {
                return Err("invalid DV rule");
            };
            for &(x, y) in slots {
                if x == y
                    || ![x, y]
                        .iter()
                        .all(|&i| matches!(hyps.get(i), Some((true, _))))
                {
                    return Err("invalid DV hypothesis slot");
                }
            }
        }
    }
    Ok(())
}

/// Apply a resolved label in a table checked by `validate`.
pub fn step(
    stack: &mut Vec<Words>,
    id: usize,
    hypotheses: &[Option<Words>],
    rules: &[Option<Rule>],
    dv: &Option<DvSpec>,
) -> Result<(), Fault> {
    if let Some(Some(h)) = hypotheses.get(id) {
        stack.push(h.clone());
        return Ok(());
    }
    let Some(Some((hyps, goal))) = rules.get(id) else {
        return Err(("invisible_reference", vec![], vec![]));
    };
    let pairs = dv
        .as_ref()
        .and_then(|d| d.2.get(&id))
        .into_iter()
        .flatten()
        .map(|&(a, b)| (hyps[a].1[1], hyps[b].1[1]));
    apply(
        stack,
        hyps.len(),
        |i| (hyps[i].0, &hyps[i].1),
        goal,
        pairs,
        dv,
    )
}

pub fn finish(stack: &[Words], goal: &[u32]) -> Result<(), Fault> {
    if stack.len() == 1 && stack[0] == goal {
        return Ok(());
    }
    Err((
        if stack.len() != 1 {
            "final_stack_size"
        } else {
            "conclusion_mismatch"
        },
        goal.to_vec(),
        stack.last().cloned().unwrap_or_default(),
    ))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn ordered_essentials_and_cross_products() {
        let rules = vec![Some((
            vec![(true, vec![0, 1]), (false, vec![0, 1]), (true, vec![0, 2])],
            vec![3, 2],
        ))];
        let mut dv = Some((
            HashSet::from([7, 8, 9]),
            HashSet::from([(7, 9)]),
            HashMap::from([(0, vec![(0, 2)])]),
        ));
        let mut stack = vec![vec![0, 8, 7], vec![0, 8, 7], vec![0, 9]];
        let old = stack.clone();
        assert_eq!(
            step(&mut stack, 0, &[None], &rules, &dv),
            Err(("disjoint_violation", vec![1, 2], vec![8, 9]))
        );
        assert_eq!(stack, old);
        dv.as_mut().unwrap().1.insert((8, 9));
        step(&mut stack, 0, &[None], &rules, &dv).unwrap();
        assert_eq!(stack, [vec![3, 9]]);
    }
}

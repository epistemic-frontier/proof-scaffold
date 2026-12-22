//! Topological batches and an iterative cycle witness in graphlib traversal order.
use super::*;
use std::collections::VecDeque;

fn cycle(edges: &[Vec<usize>], first: &[usize]) -> Vec<usize> {
    let mut seen = vec![false; edges.len()];
    let mut visiting = vec![None; edges.len()];
    for &root in first {
        if seen[root] {
            continue;
        }
        let mut stack = vec![(root, 0)];
        seen[root] = true;
        visiting[root] = Some(0);
        while let Some((node, next)) = stack.last_mut() {
            if let Some(&child) = edges[*node].get(*next) {
                *next += 1;
                if let Some(i) = visiting[child] {
                    let mut path: Vec<_> = stack[i..].iter().map(|&(v, _)| v).collect();
                    path.push(child);
                    return path;
                }
                if !seen[child] {
                    seen[child] = true;
                    visiting[child] = Some(stack.len());
                    stack.push((child, 0));
                }
            } else {
                visiting[*node] = None;
                stack.pop();
            }
        }
    }
    unreachable!("a finite graph with blocked nodes contains a cycle")
}

pub(super) fn order(units: &[InputUnit]) -> Result<Vec<usize>, Error> {
    let mut names = HashSet::new();
    let mut exporters = HashMap::new();
    let mut foundation = None;
    for (i, (name, _, kind, _, exports, _)) in units.iter().enumerate() {
        if !names.insert(name) {
            return Err(Error::Unit("duplicate unit".into()));
        }
        if *kind == FOUNDATION && foundation.replace(i).is_some() {
            return Err(Error::Unit("multiple foundations".into()));
        }
        for id in exports {
            exporters.insert(*id, i);
        }
    }

    let mut first = Vec::new();
    let mut inserted = vec![false; units.len()];
    let mut register = |id: usize| {
        if !std::mem::replace(&mut inserted[id], true) {
            first.push(id);
        }
    };
    let mut edges = vec![Vec::new(); units.len()];
    let mut count = vec![0; units.len()];
    for (i, unit) in units.iter().enumerate() {
        register(i);
        let mut deps = HashSet::new();
        for (op, _, _, site, _, refs, _) in &unit.5 {
            if *op != P {
                continue;
            }
            for id in refs {
                if let Some(&owner) = exporters.get(id) {
                    if owner != i && deps.insert(owner) {
                        if Some(i) == foundation {
                            return Err(Error::Foundation(
                                *site,
                                unit.0.clone(),
                                units[owner].0.clone(),
                            ));
                        }
                        register(owner);
                        count[i] += 1;
                        edges[owner].push(i);
                    }
                }
            }
        }
    }
    let mut ready: VecDeque<_> = first.iter().copied().filter(|&i| count[i] == 0).collect();
    let mut ordered = Vec::with_capacity(units.len());
    while let Some(i) = ready.pop_front() {
        ordered.push(i);
        for &child in &edges[i] {
            count[child] -= 1;
            if count[child] == 0 {
                ready.push_back(child);
            }
        }
    }
    if ordered.len() != units.len() {
        let path = cycle(&edges, &first);
        return Err(Error::Cycle(
            units[path[0]].3,
            path.iter().map(|&i| units[i].0.clone()).collect(),
        ));
    }
    if let Some(id) = foundation {
        let last = ordered.iter().position(|&i| i == id).unwrap();
        ordered[..=last].rotate_right(1);
    }
    Ok(ordered)
}

/// Reserve every interner name in ID order, even when absent from the header.
/// Remember the next suffix separately to keep families of collisions cheap.
pub(super) fn relocate(symbols: &[Symbol]) -> Vec<String> {
    let mut used = HashSet::new();
    let mut next: HashMap<&str, usize> = HashMap::new();
    symbols
        .iter()
        .map(|sym| {
            let name = sym.name.as_str();
            if used.insert(name.to_owned()) {
                return name.to_owned();
            }
            let cursor = next.entry(name).or_default();
            loop {
                let candidate = format!("{name}{cursor}");
                *cursor += 1;
                if used.insert(candidate.clone()) {
                    return candidate;
                }
            }
        })
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    fn input(id: u32, references: Vec<u32>) -> InputUnit {
        (
            id.to_string(),
            String::new(),
            1,
            id,
            vec![id],
            vec![(P, id, 0, id, vec![], references, String::new())],
        )
    }

    #[test]
    fn order_uses_first_appearance_and_ready_batches() {
        let units = [
            input(0, vec![2, 2, 1]),
            input(1, vec![]),
            input(2, vec![]),
            input(3, vec![]),
            input(4, vec![2]),
        ];
        assert_eq!(order(&units).unwrap(), [2, 1, 3, 4, 0]);
    }

    #[test]
    fn long_chain_and_cycle_need_no_recursion() {
        const N: u32 = 25_000;
        let mut units: Vec<_> = (0..N).map(|i| input(i, vec![i + 1])).collect();
        units[N as usize - 1] = input(N - 1, vec![]);
        assert!(order(&units).unwrap().into_iter().eq((0..N as usize).rev()));
        units[N as usize - 1] = input(N - 1, vec![0]);
        let Err(Error::Cycle(0, path)) = order(&units) else {
            panic!("missing cycle")
        };
        assert_eq!(path.len(), N as usize + 1);
        assert_eq!(&path[..2], ["0", (N - 1).to_string().as_str()]);
        assert_eq!(path.first(), path.last());
    }
}

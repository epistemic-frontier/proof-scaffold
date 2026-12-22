//! The compressed table ranks labels by frequency and stable *original* name.
//! Repeated non-leaf nodes use saves. Neither pass recurses on the proof tree.
use super::*;

#[derive(Clone, Copy)]
enum Op {
    Label(u32),
    Recall(usize),
    Save,
}

fn encode(mut n: usize, code: &mut String) {
    // One-based low digit in base 20 and bijective base 5 for the prefix.
    let low = (n - 1) % 20;
    n = (n - 1) / 20;
    let mut prefix = [0u8; 32];
    let mut i = 0;
    while n > 0 {
        prefix[i] = b'U' + ((n - 1) % 5) as u8;
        i += 1;
        n = (n - 1) / 5;
    }
    for &digit in prefix[..i].iter().rev() {
        code.push(digit as char);
    }
    code.push((b'A' + low as u8) as char);
}

pub(super) fn compress(
    proof: &[u32],
    mandatory: &[u32],
    arity: &[u32],
    symbols: &[Symbol],
) -> Result<(Vec<u32>, String), String> {
    let mut index = HashMap::new();
    let mut nodes: Vec<(u32, Vec<usize>)> = Vec::new();
    let mut incoming = Vec::new();
    let mut stack = Vec::new();
    for (step, &id) in proof.iter().enumerate() {
        let count = arity[id as usize] as usize;
        if count > stack.len() {
            return Err(format!("stack underflow at step {step}"));
        }
        let children = stack.split_off(stack.len() - count);
        let node = *index.entry((id, children.clone())).or_insert_with(|| {
            for &child in &children {
                incoming[child] += 1usize;
            }
            nodes.push((id, children));
            incoming.push(0usize);
            nodes.len() - 1
        });
        stack.push(node);
    }
    if stack.len() != 1 {
        return Err(format!(
            "expected one final stack entry, found {}",
            stack.len()
        ));
    }
    let mut work = vec![(stack[0], false)];
    let mut ops = Vec::new();
    let mut saved = vec![None; nodes.len()];
    let mut nsaved = 0;
    while let Some((i, finish)) = work.pop() {
        let (id, children) = &nodes[i];
        if finish {
            ops.push(Op::Label(*id));
            if incoming[i] >= 2 {
                saved[i] = Some(nsaved);
                nsaved += 1;
                ops.push(Op::Save);
            }
        } else if let Some(slot) = saved[i] {
            ops.push(Op::Recall(slot));
        } else if children.is_empty() {
            ops.push(Op::Label(*id));
        } else {
            work.push((i, true));
            work.extend(children.iter().rev().map(|&j| (j, false)));
        }
    }
    let mut slots: HashMap<u32, usize> = mandatory
        .iter()
        .enumerate()
        .map(|(i, &id)| (id, i + 1))
        .collect();
    let mut freq = HashMap::new();
    for &op in &ops {
        if let Op::Label(id) = op {
            if !slots.contains_key(&id) {
                *freq.entry(id).or_insert(0usize) += 1;
            }
        }
    }
    let mut table: Vec<u32> = freq.keys().copied().collect();
    table.sort_unstable_by_key(|&id| (std::cmp::Reverse(freq[&id]), symbols[id as usize].key()));
    for (i, &id) in table.iter().enumerate() {
        slots.insert(id, mandatory.len() + i + 1);
    }
    let mut code = String::new();
    for op in ops {
        match op {
            Op::Label(id) => encode(slots[&id], &mut code),
            Op::Recall(k) => encode(slots.len() + 1 + k, &mut code),
            Op::Save => code.push('Z'),
        }
    }
    Ok((table, code))
}

/// Return the browser's unique assertion edges, excluding hypotheses, unused
/// slots and recalls. Review multiplicities remain a separate relation.
pub(super) fn calls(
    image: &Image,
    mandatory: &[u32],
    refs: &[u32],
    code: &str,
) -> Result<Vec<u32>, &'static str> {
    let mut calls = Vec::new();
    let mut visit = |id: u32| {
        let row = image.symbols[id as usize].definition;
        if matches!(image.rows[row as usize][1], A | P) {
            calls.push(id);
        }
    };
    let compressed = !code.is_empty();
    let implicit = if compressed { mandatory.len() } else { 0 };
    if compressed && !crate::operations::valid_code(&[code]) {
        return Err(crate::operations::ENCODING);
    }
    let parts = [code];
    crate::operations::named(
        compressed.then_some(&parts[..]),
        implicit + refs.len(),
        |i| {
            if i >= implicit {
                visit(refs[i - implicit]);
            }
        },
    )
    .map_err(|e| e.reason)?;
    calls.sort_unstable();
    calls.dedup();
    Ok(calls)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn indices_across_multiple_prefixes() {
        for i in [1, 20, 21, 100, 120, 121, 600, 601, 620, 621, 1_000_000] {
            let mut code = String::new();
            encode(i, &mut code);
            let mut decoded = Vec::new();
            crate::operations::named(Some(&[&code]), i, |x| decoded.push(x)).unwrap();
            assert_eq!(decoded, vec![i - 1]);
        }
    }
    #[test]
    fn deep_repeated_subproof_is_iterative() {
        let syms: Vec<_> = ["h", "u", "b"]
            .into_iter()
            .map(|s| Symbol::new("U".into(), s.into(), LABEL, 0))
            .collect();
        let mut half = vec![1; 6001];
        half[0] = 0;
        let proof = [&half[..], &half[..], &[2]].concat();
        let (table, code) = compress(&proof, &[0], &[0, 1, 2], &syms).unwrap();
        assert_eq!(table, [1, 2]);
        assert_eq!(code, format!("A{}ZDC", "B".repeat(6000)));
        assert!(compress(&[0, 2], &[0], &[0, 1, 2], &syms).is_err());
    }
}

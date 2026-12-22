//! One walk for lint, the linker and replay. No expanded proof is retained.
//! A position is an ordinary token offset or a byte offset in joined ASCII code.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum Op {
    Named(usize),
    Save,
    Recall(usize),
}

#[derive(Debug, PartialEq, Eq)]
pub(crate) struct Invalid {
    pub offset: usize,
    pub reason: &'static str,
}

pub(crate) const ENCODING: &str = "invalid compressed proof encoding";
const UNKNOWN: &str = "unknown compressed proof reference";

// Grammar alone drives MM006. A well-formed but unknown slot makes the
// call relation unavailable, and must not turn into a static issue.
pub(crate) fn valid_code(parts: &[&str]) -> bool {
    let mut prev = 0;
    for b in parts.iter().flat_map(|s| s.bytes()) {
        if !b.is_ascii_uppercase() || (b == b'Z' && !(b'A'..=b'T').contains(&prev)) {
            return false;
        }
        prev = b;
    }
    prev != 0 && !(b'U'..=b'Y').contains(&prev)
}

pub(crate) fn walk<E: From<Invalid>>(
    parts: Option<&[&str]>,
    slots: usize,
    mut emit: impl FnMut(usize, Op) -> Result<(), E>,
) -> Result<(), E> {
    let Some(parts) = parts else {
        for i in 0..slots {
            emit(i, Op::Named(i))?;
        }
        return Ok(());
    };
    let mut prefix = 0usize;
    let mut bound = slots;
    let mut begin = 0;
    let mut can_save = false;
    for (i, byte) in parts.iter().flat_map(|s| s.bytes()).enumerate() {
        let unknown = Invalid {
            offset: begin,
            reason: UNKNOWN,
        };
        match byte {
            b'U'..=b'Y' => {
                prefix = prefix
                    .checked_mul(5)
                    .and_then(|p| p.checked_add(usize::from(byte - b'U' + 1)))
                    .filter(|&v| v <= usize::MAX / 20 && 20 * v < bound)
                    .ok_or(unknown)?;
                can_save = false;
                continue;
            }
            b'A'..=b'T' => {
                let slot = (prefix * 20)
                    .checked_add(usize::from(byte - b'A'))
                    .filter(|&v| v < bound)
                    .ok_or(unknown)?;
                let op = if slot < slots {
                    Op::Named(slot)
                } else {
                    Op::Recall(slot - slots)
                };
                emit(begin, op)?;
                can_save = true;
                prefix = 0;
            }
            b'Z' if can_save => {
                bound = bound.checked_add(1).ok_or(unknown)?;
                emit(i, Op::Save)?;
                can_save = false;
            }
            _ => {
                return Err(Invalid {
                    offset: i,
                    reason: ENCODING,
                }
                .into())
            }
        }
        begin = i + 1;
    }
    if prefix != 0 || begin == 0 {
        return Err(Invalid {
            offset: begin,
            reason: ENCODING,
        }
        .into());
    }
    Ok(())
}

pub(crate) fn named(
    parts: Option<&[&str]>,
    slots: usize,
    mut emit: impl FnMut(usize),
) -> Result<(), Invalid> {
    walk(parts, slots, |_, op| {
        if let Op::Named(i) = op {
            emit(i);
        }
        Ok(())
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn slots_saves_and_offsets_cross_chunk_boundaries() {
        let mut result = vec![];
        walk::<Invalid>(Some(&["U", "AZU", "B"]), 21, |i, op| {
            result.push((i, op));
            Ok(())
        })
        .unwrap();
        assert_eq!(
            result,
            [(0, Op::Named(20)), (2, Op::Save), (3, Op::Recall(0))]
        );
        let mut normal = vec![];
        named(None, 3, |s| normal.push(s)).unwrap();
        assert_eq!(normal, [0, 1, 2]);
    }
    #[test]
    fn reject_bad_characters_saves_truncation_and_overflow() {
        for s in [
            "",
            "Z",
            "AZZ",
            "AU",
            "UZ",
            "A?",
            "Aé",
            "YYYYYYYYYYYYYYYYYYYYYYYYYYYYYYYYYYYYYYYYYYYYYYYYYA",
        ] {
            assert!(named(Some(&[s]), usize::MAX - 5, |_| {}).is_err());
        }
        assert_eq!(
            named(Some(&["AB"]), 1, |_| {}).unwrap_err(),
            Invalid {
                offset: 1,
                reason: UNKNOWN
            }
        );
        assert!(named(Some(&["AZ"]), usize::MAX, |_| {}).is_err());
    }
}

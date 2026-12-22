//! Verify candidates before overwriting the previous source. The directory
//! records *new* byte offsets. It is valid only for the returned string.
use super::{Block, Previous, PREFIX};
use std::collections::HashMap;
use std::io::{self, Read};
use std::mem;

const STRIDE: usize = 2 << 20;
const SHIFT: usize = 64 << 10;
const MAX_BLOCK: usize = 1 << 20;
const WINDOW: usize = SHIFT + STRIDE + SHIFT + MAX_BLOCK;

pub(super) type Directory = HashMap<usize, usize>;

fn locate(window: &[u8], at: usize, prior: &[u8], shift: isize) -> Option<usize> {
    let guess = at.saturating_add_signed(shift);
    if window.get(guess..).is_some_and(|s| s.starts_with(prior)) {
        return Some(guess);
    }
    // Bound the work on changed and repetitive text. A miss only costs a parse.
    let lo = at.saturating_sub(SHIFT);
    let hi = (at + SHIFT + PREFIX).min(window.len());
    let key = &prior[..PREFIX];
    window
        .get(lo..hi)?
        .windows(PREFIX)
        .enumerate()
        .filter(|(_, prefix)| *prefix == key)
        .take(8)
        .map(|(i, _)| lo + i)
        .find(|&i| window[i..].starts_with(prior))
}

fn verify(
    block: &Block,
    old: &[u8],
    window: &[u8],
    left: usize,
    shift: &mut isize,
) -> Option<usize> {
    if block.end.byte - block.start.byte > MAX_BLOCK {
        return None;
    }
    let prior = &old[block.start.byte..block.end.byte];
    let at = block.start.byte - left;
    let pos = locate(window, at, prior, *shift)?;
    *shift = pos as isize - at as isize;
    Some(pos + left)
}

pub(super) fn load(
    previous: &mut Previous,
    mut reader: impl Read,
    hint: usize,
) -> io::Result<(String, Directory)> {
    let mut bytes = mem::take(&mut previous.text).into_bytes();
    let mut hits = Directory::with_capacity(previous.blocks.len());
    let mut window = Vec::with_capacity(WINDOW + 1);
    let mut blocks = previous.blocks.iter().enumerate().peekable();
    let (mut base, mut left, mut shift) = (0usize, 0usize, 0isize);
    let mut cr = false;
    loop {
        let end = base + STRIDE + SHIFT + MAX_BLOCK;
        let need = end - left - window.len();
        reader.by_ref().take(need as u64).read_to_end(&mut window)?;
        let next = (base + STRIDE).min(left + window.len());
        if next > u32::MAX as usize {
            return Err(io::Error::other("input exceeds 32-bit local symbol bound"));
        }
        // Starts are ordered and the old bytes from base onwards are intact.
        // Overlap on both sides permits relocation across a stride boundary.
        while let Some(&(i, item)) = blocks.peek() {
            let b = item.as_ref().unwrap();
            if b.start.byte >= next {
                break;
            }
            if let Some(pos) = verify(b, &bytes, &window, left, &mut shift) {
                hits.entry(pos).or_insert(i);
            }
            blocks.next();
        }
        let chunk = &window[base - left..next - left];
        cr |= chunk.contains(&b'\r');
        if next > bytes.capacity() {
            // Metadata is only a size hint. Avoid doubling on a small edit.
            let goal = next.max(hint.min(next.saturating_add(64 << 20)));
            bytes
                .try_reserve_exact(goal - bytes.len() + SHIFT)
                .map_err(io::Error::other)?;
        }
        let split = next.min(bytes.len());
        bytes[base..split].copy_from_slice(&chunk[..split - base]);
        bytes.extend_from_slice(&chunk[split - base..]);
        if next == left + window.len() {
            bytes.truncate(next);
            break;
        }
        base = next;
        let keep = base - SHIFT;
        window.drain(..keep - left);
        left = keep;
    }
    drop(window);
    if cr {
        // Raw offsets no longer apply after universal newline conversion.
        hits.clear();
        let mut written = 0;
        let mut prev = 0;
        for i in 0..bytes.len() {
            let b = bytes[i];
            if b != b'\n' || prev != b'\r' {
                bytes[written] = if b == b'\r' { b'\n' } else { b };
                written += 1;
            }
            prev = b;
        }
        bytes.truncate(written);
    }
    if bytes.capacity() / 2 > bytes.len().max(SHIFT) {
        bytes.shrink_to(bytes.len() + SHIFT);
    }
    let text = String::from_utf8(bytes)
        .map_err(|e| io::Error::new(io::ErrorKind::InvalidData, e.utf8_error()))?;
    Ok((text, hits))
}

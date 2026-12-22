//! One owned vector, two disjoint views during the walk. Only the current
//! prefix is visible through slice operations. A verified old block can still
//! move its rows out of the unread suffix. No borrowed string survives freeze.
use std::mem;
use std::ops::{Deref, DerefMut, Range};

// Reserve room for a net insertion before an unchanged block. Greater shifts
// can still be parsed, but cannot borrow overwritten rows.
const GAP: usize = 512;

#[derive(Default)]
pub(crate) struct Rows<T> {
    storage: Vec<T>,
    used: usize,
}

impl<T> Deref for Rows<T> {
    type Target = [T];

    fn deref(&self) -> &[T] {
        &self.storage[..self.used]
    }
}

impl<T> DerefMut for Rows<T> {
    fn deref_mut(&mut self) -> &mut [T] {
        &mut self.storage[..self.used]
    }
}

impl<T: Default> Rows<T> {
    pub fn recycle(mut storage: Vec<T>) -> Self {
        if !storage.is_empty() {
            if storage.capacity() - storage.len() < GAP {
                storage.reserve_exact(GAP + storage.len() / 32);
            }
            storage.resize_with(storage.len() + GAP, T::default);
            storage.rotate_right(GAP);
        }
        Self { storage, used: 0 }
    }

    pub fn push(&mut self, value: T) {
        if self.used < self.storage.len() {
            self.storage[self.used] = value;
        } else {
            self.storage.push(value);
        }
        self.used += 1;
    }

    pub fn prior(&self, range: Range<usize>) -> Option<&[T]> {
        if range.is_empty() {
            return Some(&[]);
        }
        let start = range.start + GAP;
        (start >= self.used).then(|| &self.storage[start..range.end + GAP])
    }

    pub fn take_prior(&mut self, index: usize) -> T {
        // Each restored declaration (hypothesis) advances both cursors by
        // exactly one, so a start checked by prior stays ahead of the writer.
        assert!(index + GAP >= self.used);
        mem::take(&mut self.storage[index + GAP])
    }

    pub fn finish(&mut self) {
        self.storage.truncate(self.used);
        if self.storage.capacity() > self.used + self.used / 8 + GAP {
            self.storage.shrink_to(self.used + self.used / 32 + GAP);
        }
    }

    pub fn into_vec(self) -> Vec<T> {
        assert_eq!(self.storage.len(), self.used);
        self.storage
    }
}

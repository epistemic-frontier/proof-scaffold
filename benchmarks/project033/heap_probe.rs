//! Linked only into disposable, single-threaded measurement builds.
//! Count requested bytes. This cannot see libc retention or realloc internals.
use std::alloc::{GlobalAlloc, Layout, System};
use std::sync::atomic::{AtomicUsize, Ordering::Relaxed};

struct Counter;

#[global_allocator]
static ALLOC: Counter = Counter;
static LIVE: AtomicUsize = AtomicUsize::new(0);
static PEAK: AtomicUsize = AtomicUsize::new(0);
static SAMPLES: [AtomicUsize; 10] = [const { AtomicUsize::new(0) }; 10];

fn adjust(old: usize, new: usize) {
    if new > old {
        let added = new - old;
        PEAK.fetch_max(LIVE.fetch_add(added, Relaxed) + added, Relaxed);
    } else {
        LIVE.fetch_sub(old - new, Relaxed);
    }
}

// SAFETY: all four methods delegate the same pointer and layout to System.
// Bookkeeping uses only non-allocating atomic operations, never the data.
unsafe impl GlobalAlloc for Counter {
    unsafe fn alloc(&self, l: Layout) -> *mut u8 {
        let p = unsafe { System.alloc(l) };
        if !p.is_null() {
            adjust(0, l.size());
        }
        p
    }

    unsafe fn alloc_zeroed(&self, l: Layout) -> *mut u8 {
        let p = unsafe { System.alloc_zeroed(l) };
        if !p.is_null() {
            adjust(0, l.size());
        }
        p
    }

    unsafe fn dealloc(&self, p: *mut u8, l: Layout) {
        unsafe { System.dealloc(p, l) };
        adjust(l.size(), 0);
    }

    unsafe fn realloc(&self, p: *mut u8, l: Layout, n: usize) -> *mut u8 {
        let result = unsafe { System.realloc(p, l, n) };
        if !result.is_null() {
            adjust(l.size(), n);
        }
        result
    }
}

pub fn start() {
    for dst in &SAMPLES {
        dst.store(0, Relaxed);
    }
    PEAK.store(LIVE.load(Relaxed), Relaxed);
    mark(0);
}

pub fn record(slot: usize, size: usize) {
    SAMPLES[slot].store(size, Relaxed);
}

pub fn mark(slot: usize) {
    record(slot, LIVE.load(Relaxed));
}

pub fn finish() -> [usize; 10] {
    mark(5);
    record(6, PEAK.load(Relaxed));
    std::array::from_fn(|i| SAMPLES[i].load(Relaxed))
}

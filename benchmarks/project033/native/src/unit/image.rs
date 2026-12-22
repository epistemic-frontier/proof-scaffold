//! Immutable little-endian sections. All references are local ordinals or
//! ranges. No Vec capacity, allocator addresses or host-width integers escape.
use super::{pos, Image};
use std::io::{self, Write};

pub struct Layout {
    header: [u32; 6],
    units: Vec<[u32; 9]>,
    symbols: Vec<[u32; 6]>,
    image: Image,
}

fn strings(blob: &mut Vec<u8>, a: &str, b: &str) -> Result<[u32; 3], String> {
    let lo = pos(blob.len())?;
    blob.extend_from_slice(a.as_bytes());
    let mid = pos(blob.len())?;
    blob.extend_from_slice(b.as_bytes());
    Ok([lo, mid, pos(blob.len())?])
}

impl Image {
    pub fn layout(mut self) -> Result<Layout, String> {
        let mut units = Vec::with_capacity(self.units.len());
        for unit in self.units.drain(..) {
            let [lo, mid, end] = strings(&mut self.text, &unit.name, &unit.origin)?;
            units.push([
                lo,
                mid,
                end,
                unit.kind,
                unit.site,
                unit.begin,
                unit.end,
                unit.exports.0,
                unit.exports.1,
            ]);
        }
        let mut symbols = Vec::with_capacity(self.symbols.len());
        for sym in self.symbols.drain(..) {
            let [lo, mid, end] = strings(&mut self.text, &sym.origin, &sym.name)?;
            symbols.push([lo, mid, end, sym.kind, sym.site, sym.definition]);
        }
        let header = [
            pos(units.len())?,
            pos(symbols.len())?,
            pos(self.rows.len())?,
            pos(self.labels.len())?,
            pos(self.words.len())?,
            pos(self.text.len())?,
        ];
        Ok(Layout {
            header,
            units,
            symbols,
            image: self,
        })
    }
}

impl Layout {
    pub fn size(&self) -> Result<usize, String> {
        let [u, s, r, l, w, b] = self.header.map(u64::from);
        let total = 32 + 4 * (9 * u + 6 * s + 16 * r + l + w) + b;
        if total > isize::MAX as u64 {
            return Err("unit image too large".into());
        }
        Ok(total as usize)
    }
    pub fn write(&self, mut output: impl Write) -> io::Result<()> {
        output.write_all(b"SKFDIR23")?;
        for section in [
            &self.header[..],
            self.units.as_flattened(),
            self.symbols.as_flattened(),
            self.image.rows.as_flattened(),
            &self.image.labels,
            &self.image.words,
        ] {
            for n in section {
                output.write_all(&n.to_le_bytes())?;
            }
        }
        output.write_all(&self.image.text)
    }
}

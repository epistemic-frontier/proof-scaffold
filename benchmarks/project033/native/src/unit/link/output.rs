use super::*;
use std::fmt::Write as _;

/// One relocatable result. Row sites are [line, assertion ID, origin, lo, hi,
/// source line]. Native origins are file IDs. LIR origins are OriginRefs.
pub struct Linked {
    pub text: String,
    pub order: Vec<u32>,
    pub names: Vec<String>,
    pub sites: Vec<[u32; 6]>,
    pub theorems: Vec<[u32; 3]>,
    pub edges: Vec<u32>,
}

impl Linked {
    /// Little-endian, fixed-width directories. All lengths and offsets must
    /// fit below the absent-field marker, even on 64-bit hosts.
    pub fn pack(self) -> Result<Vec<u8>, String> {
        let mut offsets = Vec::with_capacity(self.names.len() + 1);
        let mut size = 0usize;
        offsets.push(0u32);
        for name in &self.names {
            size = size.checked_add(name.len()).ok_or("name pool overflow")?;
            offsets.push(pos(size)?);
        }
        let counts = [
            pos(self.order.len())?,
            pos(self.names.len())?,
            pos(self.sites.len())?,
            pos(self.theorems.len())?,
            pos(self.edges.len())?,
            pos(size)?,
            pos(self.text.len())?,
        ];
        let mut out = Vec::new();
        let words = 7u64
            + self.order.len() as u64
            + offsets.len() as u64
            + 6 * self.sites.len() as u64
            + 3 * self.theorems.len() as u64
            + self.edges.len() as u64;
        let length = 8 + 4 * words + size as u64 + self.text.len() as u64;
        if length > isize::MAX as u64 {
            return Err("link result too large".into());
        }
        out.try_reserve_exact(length as usize)
            .map_err(|e| e.to_string())?;
        out.extend_from_slice(b"SKFDLK24");
        for section in [
            &counts[..],
            &self.order,
            &offsets,
            self.sites.as_flattened(),
            self.theorems.as_flattened(),
            &self.edges,
        ] {
            for n in section {
                out.extend_from_slice(&n.to_le_bytes());
            }
        }
        for name in self.names {
            out.extend_from_slice(name.as_bytes());
        }
        out.extend_from_slice(self.text.as_bytes());
        Ok(out)
    }
}

struct Writer {
    result: Linked,
    line: usize,
}

impl Writer {
    fn put(&mut self, text: &str) {
        self.result.text.push_str(text);
    }
    fn newline(&mut self) {
        self.result.text.push('\n');
        self.line += 1;
    }
    fn symbol(&mut self, id: u32) {
        self.result.text.push_str(&self.result.names[id as usize]);
    }
    fn terms(&mut self, ids: &[u32]) {
        for (i, &id) in ids.iter().enumerate() {
            if i != 0 {
                self.put(" ");
            }
            self.symbol(id);
        }
    }
    fn packed(&mut self, table: &[u32], code: &str) {
        self.put("  (");
        let mut width = 3;
        for id in table.iter().copied().map(Some).chain([None]) {
            let n = id
                .map(|x| self.result.names[x as usize].chars().count())
                .unwrap_or(1);
            if width + 1 + n > 80 {
                self.newline();
                self.put("  ");
                width = 2;
            } else {
                self.put(" ");
                width += 1;
            }
            if let Some(x) = id {
                self.symbol(x);
            } else {
                self.put(")");
            }
            width += n;
        }
        self.newline();
        for chunk in code.as_bytes().chunks(78) {
            self.put("  ");
            self.put(std::str::from_utf8(chunk).expect("ASCII proof"));
            self.newline();
        }
    }
    fn wrapper(&mut self, site: u32, op: &str) -> Result<(), String> {
        self.result
            .sites
            .push([pos(self.line)?, NONE, site, NONE, NONE, 0]);
        self.put(op);
        self.newline();
        Ok(())
    }

    fn body(
        &mut self,
        im: &Image,
        r: &[u32; 16],
        arity: &mut [u32],
        compress: bool,
    ) -> Result<(), Error> {
        let op = r[1];
        let id = r[2];
        let sid = if matches!(op, A | P) { id } else { NONE };
        self.result
            .sites
            .push([pos(self.line)?, sid, r[4], r[5], r[6], r[7]]);
        let body = &im.words[r[8] as usize..r[9] as usize];
        let text =
            std::str::from_utf8(&im.text[r[13] as usize..r[14] as usize]).expect("validated text");
        match op {
            OPEN => self.put("${"),
            CLOSE => self.put("$}"),
            NOTE => {
                // Match Python str.splitlines, including CRLF as a single break.
                self.line += text
                    .chars()
                    .filter(|c| {
                        matches!(
                            c,
                            '\n' | '\r' | '\x0b' | '\x0c' | '\x1c'
                                ..='\x1e' | '\u{85}' | '\u{2028}' | '\u{2029}'
                        )
                    })
                    .count()
                    - text.matches("\r\n").count();
                write!(&mut self.result.text, "$( {text} $)").unwrap();
            }
            D => {
                self.put("$d ");
                self.terms(body);
                self.put(" $.");
            }
            F | E | A | P => {
                self.symbol(id);
                self.put(match op {
                    F => " $f ",
                    E => " $e ",
                    A => " $a ",
                    _ => " $p ",
                });
                self.symbol(body[0]);
                self.put(" ");
                self.terms(&body[1..]);
                if op == P {
                    let refs = &im.words[r[9] as usize..r[10] as usize];
                    let mandatory: Vec<_> = im.words[r[10] as usize..r[11] as usize]
                        .iter()
                        .map(|&i| im.rows[i as usize][2])
                        .collect();
                    let calls = proof::calls(im, &mandatory, refs, text)
                        .map_err(|msg| Error::Decode(r[4], msg.into()))?;
                    let start = pos(self.result.edges.len())?;
                    self.result.edges.extend(calls);
                    self.result
                        .theorems
                        .push([id, start, pos(self.result.edges.len())?]);
                    self.put(" $=");
                    self.newline();
                    if !text.is_empty() {
                        self.packed(refs, text);
                    } else if compress {
                        let (table, code) = proof::compress(refs, &mandatory, arity, &im.symbols)
                            .map_err(|msg| {
                            Error::Compression(
                                r[4],
                                format!("{}: {msg}", self.result.names[id as usize]),
                            )
                        })?;
                        self.packed(&table, &code);
                    } else {
                        self.put("  ");
                        self.terms(refs);
                        self.newline();
                    }
                    self.put("$.");
                } else {
                    self.put(" $.");
                }
                arity[id as usize] = r[11] - r[10];
            }
            _ => return Err(Error::Unit("non-body instruction".into())),
        }
        self.newline();
        Ok(())
    }
}

pub(super) fn emit(im: Image, order: Vec<u32>, compress: bool) -> Result<Linked, Error> {
    let mut w = Writer {
        line: 1,
        result: Linked {
            text: String::new(),
            order,
            names: plan::relocate(&im.symbols),
            sites: Vec::with_capacity(im.rows.len()),
            theorems: Vec::new(),
            edges: Vec::new(),
        },
    };
    let mut used = vec![false; im.symbols.len()];
    let mut arity = vec![0; im.symbols.len()];
    for r in &im.rows {
        for &id in &im.words[r[8] as usize..r[9] as usize] {
            used[id as usize] = true;
        }
    }
    for (kind, op) in [(CONST, "$c"), (VAR, "$v")] {
        let mut any = false;
        for (i, sym) in im.symbols.iter().enumerate() {
            if sym.kind == kind && used[i] {
                if !any {
                    w.put(op);
                    any = true;
                }
                w.put(" ");
                w.symbol(i as u32);
            }
        }
        if any {
            w.put(" $.");
            w.newline();
        }
    }
    for unit in &im.units {
        let rows = &im.rows[unit.begin as usize..unit.end as usize];
        let wrap = unit.kind != FOUNDATION && rows.iter().any(|r| !matches!(r[1], C | V));
        if wrap {
            w.wrapper(unit.site, "${")?;
        }
        for row in rows {
            if !matches!(row[1], C | V) {
                w.body(&im, row, &mut arity, compress)?;
            }
        }
        if wrap {
            w.wrapper(unit.site, "$}")?;
        }
    }
    Ok(w.result)
}

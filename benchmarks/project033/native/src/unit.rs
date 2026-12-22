//! R23. An ordered, resolved unit stream. Slots are statement ordinals, never
//! symbol allocation order. No proof decoding, sorting of units or acceptance.
#[cfg(feature = "python")]
pub(crate) mod bridge;
#[cfg(all(feature = "operations", feature = "python"))]
mod edit;
mod image;
#[cfg(feature = "link")]
pub mod link;
mod native;
#[cfg(all(feature = "operations", feature = "python"))]
pub(crate) mod ops_bridge;
#[cfg(feature = "operations")]
pub mod replay;
#[cfg(test)]
mod tests;
pub use native::Native;

use crate::parse::ordered_frame;
use std::collections::{HashMap, HashSet};

const NONE: u32 = u32::MAX;
const CONST: u32 = 0;
const VAR: u32 = 1;
const LABEL: u32 = 2;
const FOUNDATION: u32 = 0;
const OPEN: u32 = 0;
const CLOSE: u32 = 1;
const C: u32 = 2;
const V: u32 = 3;
const D: u32 = 4;
const F: u32 = 5;
const E: u32 = 6;
const A: u32 = 7;
const P: u32 = 8;
const NOTE: u32 = 9;

fn pos(n: usize) -> Result<u32, String> {
    u32::try_from(n)
        .ok()
        .filter(|&n| n != NONE)
        .ok_or_else(|| "unit section exceeds u32".into())
}

struct Symbol {
    origin: String,
    name: String,
    kind: u32,
    site: u32,
    definition: u32,
    live: bool,
    exported: bool,
    header_owner: u32,
}

impl Symbol {
    fn new(origin: String, name: String, kind: u32, site: u32) -> Self {
        Self {
            origin,
            name,
            kind,
            site,
            definition: NONE,
            live: false,
            exported: false,
            header_owner: NONE,
        }
    }
    fn key(&self) -> (&str, &str) {
        (&self.origin, &self.name)
    }
}

struct Unit {
    name: String,
    origin: String,
    kind: u32,
    site: u32,
    begin: u32,
    end: u32,
    exports: (u32, u32),
}

#[derive(Default)]
pub struct Image {
    units: Vec<Unit>,
    symbols: Vec<Symbol>,
    rows: Vec<[u32; 16]>,
    words: Vec<u32>,
    text: Vec<u8>,
    labels: Vec<u32>,
}

impl Image {
    fn formula(&self, row: usize) -> &[u32] {
        let r = &self.rows[row];
        &self.words[r[8] as usize..r[9] as usize]
    }

    fn symbol(&self, id: u32) -> Result<&Symbol, String> {
        self.symbols
            .get(id as usize)
            .ok_or_else(|| format!("unknown symbol {id}"))
    }

    fn finish(mut self) -> Result<Self, String> {
        if self.units.is_empty() {
            return Err("empty unit closure".into());
        }
        let key = |row: &u32| {
            let r = &self.rows[*row as usize];
            (r[0], self.symbols[r[2] as usize].name.as_str())
        };
        self.labels.sort_unstable_by_key(key);
        if self.labels.windows(2).any(|w| key(&w[0]) == key(&w[1])) {
            return Err("ambiguous local label".into());
        }
        Ok(self)
    }
}

struct Statement<'a> {
    op: u32,
    label: u32,
    expr: &'a [u32],
    refs: &'a [u32],
    text: &'a str,
    site: [u32; 4],
    ordinal: u32,
}

struct Fold {
    // F11 permits ambient DV on already-resolved non-standard foundations.
    allow_ambient_d: bool,
    image: Image,
    // A persistent list of context-changing statements. A scope saves one
    // head. Restoring it drops exactly the active declarations in that scope.
    head: u32,
    scopes: Vec<u32>,
    floats: HashMap<u32, Vec<usize>>,
    essentials: Vec<usize>,
    groups: Vec<Vec<u32>>,
}

impl Default for Fold {
    fn default() -> Self {
        Self {
            allow_ambient_d: false,
            image: Image::default(),
            head: NONE,
            scopes: vec![],
            floats: HashMap::new(),
            essentials: vec![],
            groups: vec![],
        }
    }
}

impl Fold {
    fn begin(&mut self, name: String, origin: String, kind: u32, site: u32) -> Result<(), String> {
        let image = &mut self.image;
        if name.is_empty() || kind > 2 || image.units.iter().any(|u| u.name == name) {
            return Err("invalid or duplicate unit".into());
        }
        if kind == FOUNDATION && !image.units.is_empty() {
            return Err("foundation must be unique and first".into());
        }
        self.scopes.push(self.head);
        image.units.push(Unit {
            name,
            origin,
            kind,
            site,
            begin: pos(image.rows.len())?,
            end: 0,
            exports: (0, 0),
        });
        Ok(())
    }

    fn restore(&mut self) {
        let previous = self.scopes.pop().unwrap();
        let im = &mut self.image;
        while self.head != previous {
            let row = im.rows[self.head as usize];
            let body = &im.words[row[8] as usize..row[9] as usize];
            match row[1] {
                C | V => {
                    for &id in body {
                        im.symbols[id as usize].live = false;
                    }
                }
                D => {
                    self.groups.pop();
                }
                F | E => {
                    im.symbols[row[2] as usize].live = false;
                    if row[1] == F {
                        self.floats.remove(&body[1]);
                    } else {
                        self.essentials.pop();
                    }
                }
                _ => unreachable!("only context rows are chained"),
            }
            self.head = row[3];
        }
    }

    fn end(&mut self, exports: &[u32]) -> Result<(), String> {
        if self.scopes.len() != 1 {
            return Err("unclosed scope".into());
        }
        let im = &mut self.image;
        let index = im.units.len() - 1;
        let unit = &im.units[index];
        let end = pos(im.rows.len())?;
        if unit.begin == end {
            return Err("empty unit".into());
        }
        let mut seen = HashSet::new();
        for &sid in exports {
            let sym = im
                .symbols
                .get_mut(sid as usize)
                .ok_or("invalid export id")?;
            if !seen.insert(sid) {
                return Err("duplicate export".into());
            }
            if sym.kind == LABEL {
                let def = im
                    .rows
                    .get(sym.definition as usize)
                    .ok_or("undefined export")?;
                if def[0] as usize != index
                    || !(matches!(def[1], A | P)
                        || (unit.kind == FOUNDATION && def[1] == F && sym.live))
                {
                    return Err(format!("invalid hypothesis or foreign export {}", sym.name));
                }
            } else if !sym.live {
                return Err(format!("inactive vocabulary export {}", sym.name));
            }
            sym.exported = true;
        }
        let start = pos(im.words.len())?;
        im.words.extend_from_slice(exports);
        let unit = &mut im.units[index];
        unit.exports = (start, pos(im.words.len())?);
        unit.end = end;
        if unit.kind == FOUNDATION {
            self.scopes.pop();
        } else {
            self.restore();
        }
        Ok(())
    }

    fn emit(&mut self, s: Statement<'_>) -> Result<(), String> {
        let Statement {
            op,
            label,
            expr,
            refs,
            text,
            site,
            ordinal,
        } = s;
        if op == CLOSE {
            if self.scopes.len() == 1 {
                return Err("unexpected scope exit".into());
            }
            self.restore();
        }
        let im = &mut self.image;
        let unit = pos(im.units.len() - 1)?;
        let foundation = im.units[unit as usize].kind == FOUNDATION;
        let outer = self.scopes.len() == 1;
        let row = pos(im.rows.len())?;
        let prior = self.head;
        if op > NOTE
            || matches!(op, F..=P) != (label != NONE)
            || matches!(op, C..=P) == expr.is_empty()
            || (op != P && !refs.is_empty())
            || (!matches!(op, P | NOTE) && !text.is_empty())
        {
            return Err("invalid statement shape".into());
        }
        if label != NONE {
            let sym = im.symbol(label)?;
            if sym.kind != LABEL || sym.definition != NONE {
                return Err(format!("invalid or duplicate label {}", sym.name));
            }
        }
        if foundation && outer && (op == E || (op == D && !self.allow_ambient_d)) {
            return Err("top-level foundation $e/$d forbidden".into());
        }
        if matches!(op, D..=P) {
            for &id in expr {
                let sym = im.symbol(id)?;
                let imported_header = sym.header_owner != NONE && sym.header_owner != unit;
                if sym.kind == LABEL || !sym.live && !sym.exported && !imported_header {
                    return Err(format!("inactive math token {}", sym.name));
                }
                if matches!(op, E..=P) && sym.kind == VAR && !self.floats.contains_key(&id) {
                    return Err(format!("missing active $f for {}", sym.name));
                }
            }
            if op != D && im.symbol(expr[0])?.kind != CONST {
                return Err("typecode must be constant".into());
            }
        }
        match op {
            OPEN => self.scopes.push(self.head),
            CLOSE | NOTE => (),
            C | V => {
                if op == C && !outer {
                    return Err("nested $c".into());
                }
                for &id in expr {
                    let sym = im
                        .symbols
                        .get_mut(id as usize)
                        .ok_or("unknown declaration")?;
                    if sym.kind != if op == C { CONST } else { VAR } || sym.live {
                        return Err(format!("invalid or duplicate declaration {}", sym.name));
                    }
                    sym.live = true;
                }
            }
            D => {
                let mut group = expr.to_vec();
                group.sort_unstable_by_key(|&id| im.symbols[id as usize].key());
                if group.len() < 2
                    || group.windows(2).any(|w| w[0] == w[1])
                    || group.iter().any(|&id| im.symbols[id as usize].kind != VAR)
                {
                    return Err("invalid $d group".into());
                }
                self.groups.push(group);
            }
            F => {
                if expr.len() != 2
                    || im.symbol(expr[1])?.kind != VAR
                    || self.floats.contains_key(&expr[1])
                {
                    return Err("invalid or duplicate active $f".into());
                }
                self.floats.insert(expr[1], vec![row as usize]);
            }
            E => self.essentials.push(row as usize),
            A | P => {
                if op == P
                    && ((text.is_empty() && refs.is_empty())
                        || !text.bytes().all(|b| b.is_ascii_uppercase()))
                {
                    return Err("empty or malformed proof encoding".into());
                }
                for &id in refs {
                    let sym = im.symbol(id)?;
                    if sym.kind != LABEL || !sym.live {
                        return Err(format!("inactive proof reference {}", sym.name));
                    }
                    if im.rows[sym.definition as usize][0] != unit && !sym.exported {
                        return Err(format!("unexported reference {}", sym.name));
                    }
                }
            }
            _ => unreachable!(),
        }
        if label != NONE {
            let sym = &mut im.symbols[label as usize];
            sym.live = true;
            sym.definition = row;
            im.labels.push(row);
        }
        if matches!(op, C..=E) {
            self.head = row;
        }
        let begin = pos(im.words.len())?;
        im.words.extend_from_slice(expr);
        let proof = pos(im.words.len())?;
        im.words.extend_from_slice(refs);
        let slots = pos(im.words.len())?;
        let mut pairs = slots;
        if matches!(op, A | P) {
            let frame = ordered_frame(
                expr,
                &self.essentials,
                &self.floats,
                |r| im.formula(r),
                self.groups.iter().map(Vec::as_slice),
                |id| im.symbols[id as usize].key(),
            );
            im.words
                .extend(frame.hypotheses.into_iter().map(|i| i as u32));
            pairs = pos(im.words.len())?;
            for (a, b) in frame.disjoint {
                im.words.extend([a, b]);
            }
        }
        let text_begin = pos(im.text.len())?;
        im.text.extend_from_slice(text.as_bytes());
        im.rows.push([
            unit,
            op,
            label,
            prior,
            site[0],
            site[1],
            site[2],
            site[3],
            begin,
            proof,
            slots,
            pairs,
            pos(im.words.len())?,
            text_begin,
            pos(im.text.len())?,
            ordinal,
        ]);
        Ok(())
    }
}

/// Dense symbols, then already ordered Builder or read_unit statements. A
/// Builder may use vocabulary directly from its interner without $c/$v rows.
pub type Definition = (String, String, u32, u32);
pub type Instruction = (u32, u32, u32, u32, Vec<u32>, Vec<u32>, String);
pub type InputUnit = (String, String, u32, u32, Vec<u32>, Vec<Instruction>);

pub fn from_lir(defs: Vec<Definition>, units: Vec<InputUnit>) -> Result<Image, String> {
    fold_lir(defs, units, false)
}

fn fold_lir(
    defs: Vec<Definition>,
    units: Vec<InputUnit>,
    global_header: bool,
) -> Result<Image, String> {
    let mut fold = Fold {
        allow_ambient_d: global_header,
        ..Fold::default()
    };
    let mut keys = HashSet::new();
    for (origin, name, kind, site) in &defs {
        if *kind > LABEL || name.is_empty() || !keys.insert((origin, name, kind)) {
            return Err("invalid or duplicate symbol key".into());
        }
        let mut sym = Symbol::new(origin.clone(), name.clone(), *kind, *site);
        sym.live = *kind != LABEL;
        fold.image.symbols.push(sym);
    }
    // The link plan hoists exported vocabulary into the header. A consumer
    // can precede a provider when it needs only vocabulary. Do not activate
    // hypotheses or change lexical scope inside the declaration's own unit.
    if global_header {
        for (i, (_, _, _, _, exports, _)) in units.iter().enumerate() {
            for &id in exports {
                let sym = fold
                    .image
                    .symbols
                    .get_mut(id as usize)
                    .ok_or("invalid export id")?;
                if sym.kind != LABEL {
                    sym.header_owner = pos(i)?;
                }
            }
        }
    }
    // Explicit declarations retain their lexical lifetimes, including repeated
    // occurrences with the same interner key in sibling scopes.
    for (_, _, _, _, _, rows) in &units {
        for (op, _, _, _, body, _, _) in rows {
            if matches!(*op, C | V) {
                for &sid in body {
                    fold.image
                        .symbols
                        .get_mut(sid as usize)
                        .ok_or("invalid declaration id")?
                        .live = false;
                }
            }
        }
    }
    for (name, origin, kind, site, exports, rows) in units {
        fold.begin(name.clone(), origin, kind, site)?;
        for (op, label, ordinal, source, expr, refs, text) in rows {
            fold.emit(Statement {
                op,
                label,
                ordinal,
                site: [source, NONE, NONE, 0],
                expr: &expr,
                refs: &refs,
                text: &text,
            })
            .map_err(|e| format!("{name} statement {ordinal} (origin {source}): {e}"))?;
        }
        fold.end(&exports)?;
    }
    fold.image.finish()
}

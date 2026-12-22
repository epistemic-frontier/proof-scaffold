//! R24. Link resolved input, or a single R22 native stream. No proof verdict.
use super::*;

#[cfg(feature = "python")]
pub(crate) mod bridge;
mod output;
mod plan;
mod proof;
pub use output::Linked;

#[derive(Debug)]
pub enum Error {
    Unit(String),
    Cycle(u32, Vec<String>),
    Foundation(u32, String, String),
    Decode(u32, String),
    Compression(u32, String),
}

impl From<String> for Error {
    fn from(e: String) -> Self {
        Self::Unit(e)
    }
}

/// Inputs have already passed the host's name resolution and access policy.
/// No dependency on preliminary contracts, even for compressed input.
pub fn link(
    defs: Vec<Definition>,
    units: Vec<InputUnit>,
    compressed: bool,
) -> Result<Linked, Error> {
    let order = plan::order(&units)?;
    let mut slots: Vec<_> = units.into_iter().map(Some).collect();
    let ordered = order.iter().map(|&i| slots[i].take().unwrap()).collect();
    let image = fold_lir(defs, ordered, true)?;
    output::emit(
        image,
        order.into_iter().map(pos).collect::<Result<_, _>>()?,
        compressed,
    )
}

pub fn single(unit: Native, compressed: bool) -> Result<Linked, Error> {
    output::emit(unit.finish()?, vec![0], compressed)
}

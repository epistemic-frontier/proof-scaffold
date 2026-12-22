//! Borrowed, file-local queries. Indices never identify objects across revisions.
use crate::{Declaration, Hypothesis, Issue, Row, Snapshot, Symbol};

pub struct Queries<'s, 'input>(&'s Snapshot<'input>);

impl<'input> Snapshot<'input> {
    /// Failed static checks never publish a usable query set.
    pub fn queries(&self) -> Result<Queries<'_, 'input>, &[Issue]> {
        if self.issues.is_empty() {
            Ok(Queries(self))
        } else {
            Err(&self.issues)
        }
    }
}

impl<'s, 'input> Queries<'s, 'input> {
    pub fn declarations(&self) -> &'s [Declaration<'input>] {
        &self.0.declarations
    }

    pub fn lookup(&self, name: &str) -> Option<Row> {
        self.0.labels.get(&self.0.names.get(name)?).copied()
    }
    pub fn assertion(&self, name: &str) -> Option<Row> {
        self.0.assertion(name)
    }
    pub fn spelling(&self, id: Symbol) -> Option<&'input str> {
        self.0.names.pool.get(id as usize).copied()
    }
    pub fn hypothesis(&self, row: Row) -> Option<&'s Hypothesis> {
        self.0.hypotheses.get(row)
    }
    pub fn owner(&self, row: Row) -> Option<&'s str> {
        let id = self.0.declarations.get(row)?.owner?;
        Some(&self.0.owners[id])
    }
    pub fn constant_owner(&self, name: &str) -> Option<(&'s str, usize)> {
        let &(id, line) = self.0.constants.get(&self.0.names.get(name)?)?;
        Some((&self.0.owners[id], line))
    }
    /// Err means the relation is unavailable. Ok(None) means this is not a local proof.
    pub fn direct_calls(&self, row: Row) -> Result<Option<&'s [(Row, usize)]>, &'s str> {
        if let Some(why) = &self.0.unavailable_calls {
            return Err(why);
        }
        Ok(self
            .0
            .declarations
            .get(row)
            .and_then(|d| d.proof.as_ref())
            .map(|p| p.calls.as_slice()))
    }
}

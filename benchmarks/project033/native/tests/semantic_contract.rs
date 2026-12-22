//! R21. A test-only named projection over the actual single-file query API.
//! No snapshot-local identifier escapes. No projection can issue a proof verdict.

use skfd_analysis_baseline::{analyze, Snapshot};

#[derive(Debug, PartialEq)]
enum CallView<'a> {
    Invalid(Vec<&'static str>),
    MissingDeclaration,
    NotTheorem,
    Unavailable(&'a str),
    Known(Vec<(&'a str, usize)>),
}

// This projection has already requested calls, and its domain is $e/$a/$p.
// Capability negotiation and unrequested relations belong to the request layer.
fn calls<'a>(db: &'a Snapshot<'_>, name: &str) -> CallView<'a> {
    let q = match db.queries() {
        Ok(q) => q,
        Err(errors) => return CallView::Invalid(errors.iter().map(|e| e.code).collect()),
    };
    let Some(row) = q.lookup(name) else {
        return CallView::MissingDeclaration;
    };
    if q.declarations()[row].kind != "$p" {
        return CallView::NotTheorem;
    }
    match q.direct_calls(row) {
        Err(why) => CallView::Unavailable(why),
        Ok(None) => panic!("a theorem must have a proof record"),
        Ok(Some(edges)) => CallView::Known(
            edges
                .iter()
                .map(|&(i, n)| (q.spelling(q.declarations()[i].label).unwrap(), n))
                .collect(),
        ),
    }
}

#[test]
fn absence_empty_and_incomplete_have_different_answers() {
    let source = "$c T $. $v x $. fx $f T x $. a $a T x $. goal $p T x $= ( ) A $.";
    let db = analyze("x", source).unwrap();
    assert_eq!(calls(&db, "missing"), CallView::MissingDeclaration);
    assert_eq!(calls(&db, "a"), CallView::NotTheorem);
    assert_eq!(calls(&db, "goal"), CallView::Known(vec![]));

    let broken = source.replace("( ) A", "( ) B");
    let db = analyze("x", &broken).unwrap();
    assert!(matches!(calls(&db, "goal"), CallView::Unavailable(_)));
    let hidden = source.replace("( ) A", "( missing ) A");
    let db = analyze("x", &hidden).unwrap();
    assert_eq!(calls(&db, "goal"), CallView::Invalid(vec!["MM005"]));
}

#[test]
fn old_row_can_designate_a_different_assertion() {
    let old = analyze("x", "$c T $. a $a T $. goal $p T $= a $.").unwrap();
    let new = analyze("x", "$c T $. b $a T $. a $a T $. goal $p T $= a $.").unwrap();
    let before = old.queries().ok().unwrap();
    let after = new.queries().ok().unwrap();
    assert_eq!(before.assertion("a"), after.assertion("b"));
    assert_ne!(before.assertion("a"), after.assertion("a"));
    assert_eq!(calls(&old, "goal"), CallView::Known(vec![("a", 1)]));
    assert_eq!(calls(&old, "goal"), calls(&new, "goal"));
}

#[test]
fn a_table_change_and_a_recall_change_have_different_effects() {
    let source = "$c T $. a $a T $. spare $a T $. ${ h1 $e T $. h2 $e T $. join $a T $. $} \
                  goal $p T $= ( a join spare ) AZDB $.";
    let original = analyze("x", source).unwrap();
    let shorter = source.replace("join spare ) AZDB", "join ) AZCB");
    let no_spare = analyze("x", &shorter).unwrap();
    let expanded = source.replace("AZDB", "AAB");
    let twice = analyze("x", &expanded).unwrap();
    assert_eq!(calls(&original, "goal"), calls(&no_spare, "goal"));
    assert_eq!(
        calls(&original, "goal"),
        CallView::Known(vec![("a", 1), ("join", 1)])
    );
    assert_eq!(
        calls(&twice, "goal"),
        CallView::Known(vec![("a", 2), ("join", 1)])
    );
}

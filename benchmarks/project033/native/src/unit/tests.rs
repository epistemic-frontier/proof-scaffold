use super::*;
use crate::frontend::walk;

fn source(text: &str) -> Result<Image, String> {
    let mut unit = Native::new("book".into(), 1)?;
    walk(
        text.as_bytes().to_vec(),
        |_, _, _| panic!(),
        |id, ev| unit.event(id, ev),
    )
    .unwrap();
    unit.finish()
}

#[test]
fn ordered_public_slots_are_a_subsequence_of_the_full_scope() {
    let image=source("$c T $. $v x y z $. fx $f T x $. ${ h $e T x $. fy $f T y $. fz $f T z $. $d z x y $. $d y x $. a $a T y $. $} b $a T x $.").unwrap();
    let a = image.rows[9];
    assert_eq!(&image.words[a[10] as usize..a[11] as usize], &[2, 4, 5]);
    assert_eq!(a[12] - a[11], 2);
    assert_eq!(a[3], 8);
    let b = image.rows[11];
    assert_eq!(b[3], 2);
    assert_eq!(b[11] - b[10], 1);
    assert_eq!(b[12] - b[11], 0);
}

#[test]
fn duplicate_table_entries_and_empty_tables_are_preserved() {
    let image = source("$c T $. a $a T $. p $p T $= ( a a ) A ZC $. q $p T $= ( ) B $.").unwrap();
    let p = image.rows[2];
    assert_eq!(p[10] - p[9], 2);
    assert_eq!(&image.text, b"AZCB");
    // Whether B is a valid step belongs to decoding after ordering.
    let layout = image.layout().unwrap();
    let mut bytes = Vec::new();
    layout.write(&mut bytes).unwrap();
    assert_eq!(bytes.len(), layout.size().unwrap());
    assert_eq!(&bytes[..8], b"SKFDIR23");
}

#[test]
fn declarations_in_sibling_blocks_share_a_key_but_have_distinct_sites() {
    let im = source(
        "$c T $. ${ $v x $. f $f T x $. a $a T x $. $} ${ $v x $. g $f T x $. b $a T x $. $}",
    )
    .unwrap();
    assert_eq!(im.formula(2), im.formula(7));
    assert_ne!(im.rows[2][5], im.rows[7][5]);
    assert_eq!(im.rows[4][3], 3);
    assert_eq!(im.rows[9][3], 8);
}

#[test]
fn reject_incomplete_contexts_and_bad_bindings() {
    for bad in [
        "$c T $. $v x $. a $a T x $.",
        "$c T $. $v x $. f $f T x $. g $f T x $.",
        "$c T $. ${ $v x $. $} f $f T x $.",
        "$c T $. ${ h $e T $. $} p $p T $= ( h ) A $.",
        "$c T $. p $p T $= p $.",
        "$c T $. $v x $. $d x x $.",
        "$c T $. $v x $. $d T x $.",
        "$c T $. ${",
        "$c T $. $}",
        "$c T $. ${ $c U $. $}",
    ] {
        assert!(source(bad).is_err(), "{bad}");
    }
}

#[test]
fn invalid_lir_ids_and_spurious_exports_are_errors() {
    let defs = vec![("x".to_string(), "T".to_string(), CONST, 0)];
    for step in [
        (C, NONE, 0, 0, vec![1], vec![], String::new()),
        (D, NONE, 0, 0, vec![], vec![], String::new()),
        (F, 0, 0, 0, vec![0, 0], vec![], String::new()),
        (A, 1, 0, 0, vec![0], vec![], String::new()),
    ] {
        assert!(from_lir(
            defs.clone(),
            vec![("x".into(), "x".into(), 1, 0, vec![], vec![step])]
        )
        .is_err());
    }
    assert!(from_lir(
        defs,
        vec![(
            "x".into(),
            "x".into(),
            1,
            0,
            vec![1],
            vec![(C, NONE, 0, 0, vec![0], vec![], String::new())]
        )]
    )
    .is_err());
}

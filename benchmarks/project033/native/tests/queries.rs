use skfd_analysis_baseline::analyze;

#[test]
fn interleaving_essential_variables_and_scope_exit() {
    let db = analyze(
        "local.mm",
        "$v x y z $. x0 $f T x $. ${ p $e T y $. y0 $f T y $. z0 $f T z $. \
         $d z y x $. $d x y $. a $a T x $. $} b $a T x $.",
    )
    .unwrap();
    let q = db.queries().ok().unwrap();
    assert_eq!(q.lookup("p"), Some(0));
    assert_eq!(q.assertion("p"), None);
    let frame = q.declarations()[q.assertion("a").unwrap()]
        .contract
        .as_ref()
        .unwrap();
    let names: Vec<_> = frame
        .hypotheses
        .iter()
        .map(|i| q.spelling(q.hypothesis(*i).unwrap().label).unwrap())
        .collect();
    assert_eq!(names, ["x0", "p", "y0"]);
    assert_eq!(frame.disjoint.len(), 1);
    let (x, y) = frame.disjoint[0];
    assert_eq!((q.spelling(x), q.spelling(y)), (Some("x"), Some("y")));
    let b = q.declarations()[q.assertion("b").unwrap()]
        .contract
        .as_ref()
        .unwrap();
    assert!(b.disjoint.is_empty());
    assert_eq!(b.hypotheses.len(), 1);
}

#[test]
fn calls_distinguish_unused_slots_saves_and_inactive_hypotheses() {
    let db = analyze(
        "x",
        "a $a A $. b $a B $. spare $a C $. t $p A $= ( a b spare ) BZDAAB $.",
    )
    .unwrap();
    let q = db.queries().ok().unwrap();
    let id = q.lookup("t").unwrap();
    assert_eq!(
        q.declarations()[id]
            .proof
            .as_ref()
            .unwrap()
            .references
            .len(),
        3
    );
    assert_eq!(q.direct_calls(id).unwrap().unwrap(), &[(1, 2), (0, 2)]);
    assert_eq!(q.direct_calls(0).unwrap(), None);
    let bad = analyze("x", "${ e $e A $. $} t $p A $= e $.").unwrap();
    assert_eq!(bad.queries().err().unwrap()[0].code, "MM005");
}

#[test]
fn unknown_recall_makes_calls_unavailable() {
    let db = analyze("x", "a $a A $. t $p A $= ( a ) B $.").unwrap();
    let q = db.queries().ok().unwrap();
    assert_eq!(
        q.direct_calls(1).unwrap_err(),
        "t: unknown compressed proof reference"
    );
}

#[test]
fn matches_ignore_hypothesis_labels_but_keep_order_and_disjointness() {
    let db = analyze(
        "x",
        "a $a A $. ${ x $f T x $. y $f T y $. t $p T x y $= a $. $} \
        ${ x1 $f T x $. y1 $f T y $. u $p T x y $= a $. $d y x $. v $p T x y $= a $. $} \
        ${ y2 $f T y $. x2 $f T x $. w $p T x y $= a $. $}",
    )
    .unwrap();
    let q = db.queries().ok().unwrap();
    assert_eq!(q.declarations()[2].earlier, Some(1));
    assert_eq!(q.declarations()[3].earlier, None);
    assert_eq!(q.declarations()[4].earlier, None);
}

#[test]
fn sections_and_last_leading_note() {
    let db = analyze(
        "x",
        "$( #*#* Mathbox for X Y #*#* $)\n$c A $. $( skipped $) \
        $( first\nsecond $) a $a A $( (End of X Y's mathbox.) $) $. \
        $( (End of X Y's mathbox.) $) b $a A $.",
    )
    .unwrap();
    let q = db.queries().ok().unwrap();
    assert_eq!(q.owner(0), Some("X Y"));
    assert_eq!(q.owner(1), None);
    assert_eq!(q.constant_owner("A"), Some(("X Y", 2)));
    assert_eq!(
        q.declarations()[0].note.words().collect::<Vec<_>>(),
        [(2, "first"), (3, "second")]
    );
}

#[test]
fn no_partial_answers_for_includes_or_static_errors() {
    assert!(analyze("entry", "$[ library.mm $]").is_err());
    let commented = analyze("entry", "$( $[ library.mm $] $) a $a A $.").unwrap();
    assert!(commented.queries().is_ok());
    for input in [
        "",
        "${",
        "$}",
        "$d x x $.",
        "$( missing",
        "t $p A $= ? $.",
        "a $a A $. a $a B $.",
    ] {
        let db = analyze("entry", input).unwrap();
        assert!(db.queries().is_err(), "{input}");
    }
}

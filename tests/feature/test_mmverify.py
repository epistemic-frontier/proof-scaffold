from __future__ import annotations

from pathlib import Path

import pytest

from skfd.verifier import mmverify


def _write_mm(path: Path, text: str) -> None:
    path.write_text(text.strip() + "\n", encoding="utf-8")


def test_mmverify_minimal_proof(tmp_path: Path) -> None:
    mm_file = tmp_path / "t.mm"
    _write_mm(
        mm_file,
        """
$c wff $. 
$v ph $. 
wph $f wff ph $. 
ax1 $a wff ph $. 
th1 $p wff ph $= wph ax1 $. 
""",
    )

    mm = mmverify.MM()
    with mm_file.open() as f:
        mm.read(mmverify.toks(f))

    assert "th1" in mm.labels


def test_mmverify_error_stack_underflow(tmp_path: Path) -> None:
    mm_file = tmp_path / "bad.mm"
    _write_mm(
        mm_file,
        """
$c wff $. 
$v ph $. 
wph $f wff ph $. 
ax1 $a wff ph $. 
th1 $p wff ph $= ax1 $. 
""",
    )

    mm = mmverify.MM()
    with mm_file.open() as f:
        with pytest.raises(mmverify.MMError):
            mm.read(mmverify.toks(f))


def test_mmverify_disjoint_violation(tmp_path: Path) -> None:
    mm_file = tmp_path / "disj.mm"
    _write_mm(
        mm_file,
        """
$c wff |- ( ) -> $. 
$v ph ps $. 
wph $f wff ph $. 
wps $f wff ps $. 
$d ph ps $. 
ax1 $a wff ( ph -> ps ) $. 
# violate disjoint by substituting same var
th1 $p wff ( ph -> ph ) $= wph wph ax1 $. 
""",
    )

    mm = mmverify.MM()
    with mm_file.open() as f:
        with pytest.raises(mmverify.MMError):
            mm.read(mmverify.toks(f))


def test_mmverify_include_reads_file_once(tmp_path: Path) -> None:
    inc = tmp_path / "inc.mm"
    _write_mm(
        inc,
        """
$c wff $. 
""",
    )
    mm_file = tmp_path / "main.mm"
    _write_mm(
        mm_file,
        f"""
$[ {inc} $] 
$[ {inc} $] 
$v ph $. 
wph $f wff ph $. 
ax1 $a wff ph $. 
th1 $p wff ph $= wph ax1 $. 
""",
    )
    mm = mmverify.MM()
    with mm_file.open() as f:
        t = mmverify.toks(f)
        mm.read(t)
    assert len(t.imported_files) == 1


def test_mmverify_include_not_terminated_raises(tmp_path: Path) -> None:
    mm_file = tmp_path / "badinc.mm"
    _write_mm(
        mm_file,
        """
$[ x.mm $. 
""",
    )
    mm = mmverify.MM()
    with mm_file.open() as f:
        with pytest.raises(mmverify.MMError):
            mm.read(mmverify.toks(f))


def test_mmverify_eof_before_dot_raises(tmp_path: Path) -> None:
    mm_file = tmp_path / "eof.mm"
    _write_mm(
        mm_file,
        """
$c wff
""",
    )
    mm = mmverify.MM()
    with mm_file.open() as f:
        with pytest.raises(mmverify.MMError):
            mm.read(mmverify.toks(f))


def test_mmverify_const_redefined_raises(tmp_path: Path) -> None:
    mm_file = tmp_path / "redef.mm"
    _write_mm(
        mm_file,
        """
$c wff $. 
$c wff $. 
""",
    )
    mm = mmverify.MM()
    with mm_file.open() as f:
        with pytest.raises(mmverify.MMError):
            mm.read(mmverify.toks(f))


def test_mmverify_var_redefined_as_const_raises(tmp_path: Path) -> None:
    mm_file = tmp_path / "var_conflict.mm"
    _write_mm(
        mm_file,
        """
$c ph $. 
$v ph $. 
""",
    )
    mm = mmverify.MM()
    with mm_file.open() as f:
        with pytest.raises(mmverify.MMError):
            mm.read(mmverify.toks(f))


def test_mmverify_f_missing_label_raises(tmp_path: Path) -> None:
    mm_file = tmp_path / "f_nolabel.mm"
    _write_mm(
        mm_file,
        """
$c wff $. 
$v ph $. 
$f wff ph $. 
""",
    )
    mm = mmverify.MM()
    with mm_file.open() as f:
        with pytest.raises(mmverify.MMError):
            mm.read(mmverify.toks(f))


def test_mmverify_f_wrong_length_raises(tmp_path: Path) -> None:
    mm_file = tmp_path / "f_len.mm"
    _write_mm(
        mm_file,
        """
$c wff $. 
$v ph $. 
wph $f wff ph extra $. 
""",
    )
    mm = mmverify.MM()
    with mm_file.open() as f:
        with pytest.raises(mmverify.MMError):
            mm.read(mmverify.toks(f))


def test_mmverify_p_missing_proof_after_equals_raises(tmp_path: Path) -> None:
    mm_file = tmp_path / "p_missing_proof.mm"
    _write_mm(
        mm_file,
        """
$c wff $. 
$v ph $. 
wph $f wff ph $. 
ax1 $a wff ph $. 
th1 $p wff ph $. 
""",
    )
    mm = mmverify.MM()
    with mm_file.open() as f:
        with pytest.raises(mmverify.MMError):
            mm.read(mmverify.toks(f))


def test_mmverify_stack_has_more_than_one_entry_raises(tmp_path: Path) -> None:
    mm_file = tmp_path / "stack2.mm"
    _write_mm(
        mm_file,
        """
$c wff $. 
$v ph ps $. 
wph $f wff ph $. 
wps $f wff ps $. 
ax1 $a wff ph $. 
th1 $p wff ph $= wph wps $. 
""",
    )
    mm = mmverify.MM()
    with mm_file.open() as f:
        with pytest.raises(mmverify.MMError):
            mm.read(mmverify.toks(f))


def test_mmverify_compressed_proof(tmp_path: Path) -> None:
    mm_file = tmp_path / "compressed.mm"
    _write_mm(
        mm_file,
        """
$( a comment that should be skipped $)
$c wff $. 
$v ph $. 
wph $f wff ph $. 
ax1 $a wff ph $. 
th1 $p wff ph $= ( ax1 ) AB $. 
""",
    )
    mm = mmverify.MM()
    with mm_file.open() as f:
        mm.read(mmverify.toks(f))
    assert "th1" in mm.labels


@pytest.mark.parametrize("encoded", ["A!", "A?", "AU", "Z", "AZZ", "AUZA", "B", ""])
def test_malformed_compressed_steps(tmp_path: Path, encoded: str) -> None:
    path = tmp_path / "bad.mm"
    _write_mm(path, f"$c t $. a $a t $. th $p t $= ( a ) {encoded} $.")
    with path.open() as stream, pytest.raises(mmverify.MMError):
        mmverify.MM().read(mmverify.toks(stream))


def test_compressed_sharing_checks_each_rule_once(tmp_path: Path) -> None:
    from unittest.mock import patch

    path = tmp_path / "shared.mm"
    rules = "$c t $. a $a t $. ${ left $e t $. right $e t $. join $a t $. $}"
    # At level i, save the current formula, recall it, and consume both copies.
    # The last recall uses index 21 (UA), split across whitespace.
    padding = " ".join(f"r{i} $a t $." for i in range(14))
    labels = " ".join(f"r{i}" for i in range(14))
    recalls = ["Q", "R", "S", "T", "U A"]
    body = "A" + "".join("Z" + recall + "B" for recall in recalls)
    _write_mm(path, f"{rules} {padding} th $p t $= ( a join {labels} ) {body} $.")
    mm = mmverify.MM()
    with patch.object(
        mm, "apply_subst", wraps=mm.apply_subst
    ) as apply, path.open() as stream:
        mm.read(mmverify.toks(stream))
    assert apply.call_count == 1 + 3 * len(recalls)


@pytest.mark.parametrize("proof", ["a a join", "( a join ) AZCB"])
def test_recalled_formula_checked_by_consumer(tmp_path: Path, proof: str) -> None:
    path = tmp_path / "consumer.mm"
    rules = "$c t u $. a $a t $. ${ left $e t $. right $e u $. join $a t $. $}"
    _write_mm(path, f"{rules} th $p t $= {proof} $.")
    with path.open() as stream, pytest.raises(mmverify.MMError, match="hypothesis"):
        mmverify.MM().read(mmverify.toks(stream))


@pytest.mark.parametrize("table", ["( ax", "( unknown )", "( hidden )", "( fx )"])
def test_invalid_compressed_table(tmp_path: Path, table: str) -> None:
    path = tmp_path / "table.mm"
    rules = "$c t $. $v x y $. fx $f t x $. ${ hidden $f t y $. $} ax $a t x $."
    _write_mm(path, f"{rules} th $p t x $= {table} A $.")
    with path.open() as stream, pytest.raises(mmverify.MMError):
        mmverify.MM().read(mmverify.toks(stream))


@pytest.mark.parametrize("proof", ["( ) B", "h fx rule"])
def test_interleaved_mandatory_frame(tmp_path: Path, proof: str) -> None:
    path = tmp_path / "interleaved.mm"
    _write_mm(
        path,
        f"$c t $. $v x $. ${{ h $e t $. fx $f t x $. rule $a t x $. th $p t x $= {proof} $. $}}",
    )
    with path.open() as stream:
        mmverify.MM().read(mmverify.toks(stream))


def test_reject_reordered_frame(tmp_path: Path) -> None:
    path = tmp_path / "reordered.mm"
    _write_mm(
        path, "$c t $. $v x $. ${ h $e t $. fx $f t x $. th $p t x $= ( ) A $. $}"
    )
    with path.open() as stream, pytest.raises(mmverify.MMError):
        mmverify.MM().read(mmverify.toks(stream))


def test_reject_duplicate_active_floating_type(tmp_path: Path) -> None:
    path = tmp_path / "duplicate.mm"
    _write_mm(path, "$c t u $. $v x $. fx $f t x $. ${ gx $f u x $. $}")
    with path.open() as stream, pytest.raises(
        mmverify.MMError, match="already defined"
    ):
        mmverify.MM().read(mmverify.toks(stream))

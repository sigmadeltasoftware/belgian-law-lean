import BeLaw.Basic
/-!
# BeLawTest.Hand: a hand-written data set with one seeded case of each class

Each theorem states the exact list that a check must return.
`tests/test_lean_core.py` builds this file and then builds mutated copies that must fail.
-/
namespace BeLawTest
open BeLaw

def index : T Nat := .node (.node .leaf 10 .leaf) 20 (.node .leaf 30 .leaf)

def h100 : Node := ⟨"heading", "TITEL I", 100, 0, true, [], 0⟩
def a101 : Node := ⟨"article", "1.", 101, 4, true, [1001, 1002], 1002⟩
def a102 : Node := ⟨"article", "2.", 102, 4, false, [1003], 0⟩
def a103 : Node := ⟨"article", "3.", 103, 0, true, [1004], 1004⟩

def d20 : Doc := ⟨20, 2000000020, "Decreet", "2009-05-08", false, true, true,
  .node (.node (.node .leaf h100 .leaf) a101 .leaf) a102 (.node .leaf a103 .leaf)⟩
def d30 : Doc := ⟨30, 0, "Wet", "1967-10-10", true, false, true, .leaf⟩

def docRels : List DocRel := [
  ⟨1, 6, 10, 2⟩,
  ⟨2, 6, 99, 0⟩,
  ⟨3, 1, 30, 2⟩]

def artRels : List ArtRel := [
  ⟨11, 5, 0, 20, 1, d20, 101, 1002, "1.", 2⟩,
  ⟨12, 5, 0, 99, 0, Doc.absent, 101, 1002, "1.", 0⟩,
  ⟨13, 5, 0, 30, 3, d30, 5, 6, "1.", 0⟩,
  ⟨14, 5, 0, 20, 1, d20, 999, 1002, "1.", 0⟩,
  ⟨15, 5, 0, 20, 1, d20, 101, 7777, "1.", 2⟩,
  ⟨16, 5, 0, 20, 1, d20, 101, 1002, "1bis.", 2⟩,
  ⟨17, 5, 0, 20, 1, d20, 102, 1003, "2.", 1⟩,
  ⟨18, 7, 555, 20, 1, d20, 101, 1001, "1.", 2⟩,
  ⟨19, 5, 0, 20, 1, d20, 100, 0, "TITEL I", 4⟩,
  ⟨20, 5, 0, 20, 1, d20, 101, 1002, "", 2⟩]

theorem at_leaf : (T.leaf : T Nat).at 1 = none := by decide +kernel
theorem at_zero : index.at 0 = none := by decide +kernel
theorem at_root : index.at 1 = some 20 := by decide +kernel
theorem at_absent : index.at 4 = none := by decide +kernel

theorem doc_faults : docFaults index docRels = [2, 3] := by decide +kernel
theorem art_doc_faults : artDocFaults index artRels = [12] := by decide +kernel
theorem art_no_content : artNoContent index artRels = [13] := by decide +kernel
theorem art_faults : artFaults index artRels = [14, 19] := by decide +kernel
theorem art_nr_faults : artNrFaults index artRels = [16] := by decide +kernel
theorem art_not_live : artNotLive index artRels = [17] := by decide +kernel
theorem art_old_ver : artOldVer index artRels = [15, 18] := by decide +kernel

def disposition : Node := ⟨"disposition", "1.a", 9, 0, false, [], 0⟩
def judgment : Doc := ⟨20, 2000000020, "Judgment", "2009-05-08", false, true, false,
  .node .leaf disposition .leaf⟩
def judgmentRef : ArtRel := ⟨21, 5, 0, 20, 1, judgment, 9, 0, "1.a", 1⟩

example : artFaults index [judgmentRef] = [] ∧ artNrFaults index [judgmentRef] = [] ∧
    artNotLive index [judgmentRef] = [] := by decide +kernel

def indexationNotice : Doc := ⟨20, 2000000020, "Gazette notice", "2000-01-01", false, true, false,
  .node .leaf ⟨"notice", "indexation", 9, 0, false, [], 0⟩ .leaf⟩
def noticeRef : ArtRel := ⟨22, 5, 0, 20, 1, indexationNotice, 9, 0, "indexation", 1⟩

example : artFaults index [noticeRef] = [] ∧ artNrFaults index [noticeRef] = [] ∧
    artNotLive index [noticeRef] = [] ∧ artOldVer index [noticeRef] = [] := by decide +kernel

end BeLawTest

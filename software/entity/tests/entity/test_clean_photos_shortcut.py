"""Validate the serialized native flow without reading or changing a photo library."""

import plistlib
from pathlib import Path

SOURCE = (
    Path(__file__).resolve().parents[2] / "remote/shortcuts/Entity Clean Photos.wflow"
)


def test_clean_photos_uses_two_independent_whole_library_counts():
    shortcut = plistlib.loads(SOURCE.read_bytes())
    assert shortcut["WFWorkflowName"] == "Entity Clean Photos"
    assert not shortcut["WFWorkflowHasShortcutInputVariables"]
    assert (
        shortcut["WFWorkflowTypes"] == []
        and shortcut["WFWorkflowInputContentItemClasses"] == []
    )
    actions = shortcut["WFWorkflowActions"]
    assert [
        a["WFWorkflowActionIdentifier"].removeprefix("is.workflow.actions.")
        for a in actions
    ] == [
        "nothing",
        "filter.photos",
        "count",
        "conditional",
        "deletephotos",
        "conditional",
        "nothing",
        "filter.photos",
        "count",
        "conditional",
        "alert",
        "conditional",
        "alert",
        "conditional",
    ]
    params = [a["WFWorkflowActionParameters"] for a in actions]
    for query, count, branch in [(1, 2, 3), (7, 8, 9)]:
        assert not params[query - 1]
        assert set(params[query]) == {"WFContentItemLimitEnabled", "UUID"}
        assert params[query]["WFContentItemLimitEnabled"] is False
        assert params[count]["WFCountType"] == "Items"
        assert params[count]["Input"]["Value"]["OutputUUID"] == params[query]["UUID"]
        assert (
            params[branch]["WFInput"]["Variable"]["Value"]["OutputUUID"]
            == params[count]["UUID"]
        )
        assert params[branch]["WFNumberValue"] == 0
    assert params[1]["UUID"] != params[7]["UUID"]
    assert params[2]["UUID"] != params[8]["UUID"]
    assert params[3]["WFCondition"] == 2  # initial count > 0
    assert params[3]["WFControlFlowMode"] == 0
    assert params[4] == {"photos": params[2]["Input"]}
    assert params[5]["WFControlFlowMode"] == 2
    assert params[3]["GroupingIdentifier"] == params[5]["GroupingIdentifier"]
    assert params[9]["WFCondition"] == 4  # remaining count == 0
    assert [params[i]["WFControlFlowMode"] for i in (9, 11, 13)] == [0, 1, 2]
    assert len({params[i]["GroupingIdentifier"] for i in (9, 11, 13)}) == 1
    for i in (10, 12):
        assert params[i]["WFAlertActionTitle"] == "Entity Clean Photos"
        assert not params[i]["WFAlertActionCancelButtonShown"]
    assert params[10]["WFAlertActionMessage"] == "Galería vacía / Gallery empty"
    remains = params[12]["WFAlertActionMessage"]["Value"]
    text = "Quedan elementos / Items remain · "
    assert remains["string"] == text + "\ufffc"
    assert remains["attachmentsByRange"] == {
        "{" + str(len(text)) + ", 1}": params[9]["WFInput"]["Variable"]["Value"]
    }

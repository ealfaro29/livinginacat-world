"""Check the iPhone clipboard-to-search data flow and the exact Apple regex semantics."""

import json
import plistlib
import shutil
import subprocess
from pathlib import Path

import pytest

SHORTCUTS = Path(__file__).resolve().parents[2] / "remote/shortcuts"
DESTINATIONS = {
    "Instagram": "https://www.instagram.com/explore/search/keyword/?q=",
    "YouTube": "https://www.youtube.com/results?search_query=",
    "X": "https://x.com/search?q=",
}


def workflow(service):
    return plistlib.loads((SHORTCUTS / f"Entity {service} Search.wflow").read_bytes())


def token_parts(token):
    data = token["Value"]
    return data["string"], [
        data["attachmentsByRange"]["{" + str(i) + ", 1}"]
        for i, char in enumerate(data["string"])
        if char == "\ufffc"
    ]


@pytest.mark.parametrize("service,base", DESTINATIONS.items())
def test_text_only_clipboard_opens_a_fixed_results_url(service, base):
    source = workflow(service)
    assert source["WFWorkflowName"] == f"Entity {service} Search"
    assert source["WFWorkflowInputContentItemClasses"] == ["WFStringContentItem"]
    assert source["WFWorkflowHasShortcutInputVariables"] is True
    actions = source["WFWorkflowActions"]
    params = [action["WFWorkflowActionParameters"] for action in actions]
    labels = [
        action["WFWorkflowActionIdentifier"].removeprefix("is.workflow.actions.")
        for action in actions
    ]
    assert labels == [
        "conditional",
        "gettext",
        "conditional",
        "getclipboard",
        "conditional",
        "conditional",
        "alert",
        "exit",
        "conditional",
        "gettext",
        "getitemtype",
        "getitemtype",
        "conditional",
        "alert",
        "exit",
        "conditional",
        "text.replace",
        "text.match",
        "conditional",
        "alert",
        "exit",
        "conditional",
        "conditional",
        "setclipboard",
        "conditional",
        "getclipboard",
        "getitemtype",
        "conditional",
        "alert",
        "exit",
        "conditional",
        "text.replace",
        "text.match",
        "conditional",
        "alert",
        "exit",
        "conditional",
        "urlencode",
        "url",
        "openurl",
    ]

    def outputs(token):
        return [item["OutputUUID"] for item in token_parts(token)[1]]

    for i, j in [(0, 4), (5, 8), (12, 15), (18, 21), (22, 24), (27, 30), (33, 36)]:
        assert [params[k]["WFControlFlowMode"] for k in (i, j)] == [0, 2]
        assert params[i]["GroupingIdentifier"] == params[j]["GroupingIdentifier"]
    assert params[2]["GroupingIdentifier"] == params[0]["GroupingIdentifier"]
    assert params[2]["WFControlFlowMode"] == 1
    shortcut_input = {"Type": "ExtensionInput"}
    assert params[0]["WFInput"]["Variable"]["Value"] == shortcut_input
    assert token_parts(params[1]["WFTextActionText"])[1] == [shortcut_input]
    assert all(" / " in params[i]["WFAlertActionMessage"] for i in (6, 13, 19, 28, 34))
    assert params[10]["WFInput"]["Value"]["OutputUUID"] == params[9]["UUID"]
    assert params[11]["WFInput"]["Value"]["OutputUUID"] == params[4]["UUID"]
    assert params[26]["WFInput"]["Value"]["OutputUUID"] == params[25]["UUID"]
    for i, target, condition in [
        (5, 4, 101),
        (12, 11, 5),
        (18, 17, 101),
        (27, 26, 5),
        (33, 32, 101),
    ]:
        assert params[i]["WFCondition"] == condition
        assert (
            params[i]["WFInput"]["Variable"]["Value"]["OutputUUID"]
            == params[target]["UUID"]
        )
    for i in (12, 27):
        assert outputs(params[i]["WFConditionalActionString"]) == [params[10]["UUID"]]
    for i, target in ((16, 4), (31, 25)):
        assert outputs(params[i]["WFInput"]) == [params[target]["UUID"]]
        assert params[i]["WFReplaceTextRegularExpression"] is True
        assert params[i]["WFReplaceTextReplace"] == ""
    assert outputs(params[17]["text"]) == [params[16]["UUID"]]
    assert params[22]["WFInput"]["Variable"]["Value"] == shortcut_input
    assert params[23]["WFInput"]["Value"]["OutputUUID"] == params[16]["UUID"]
    assert params[23]["WFLocalOnly"] is True
    assert token_parts(params[32]["text"])[0] == "\ufffc\n\ufffc"
    assert outputs(params[32]["text"]) == [params[16]["UUID"], params[31]["UUID"]]
    assert params[37]["WFEncodeMode"] == "Encode"
    assert outputs(params[37]["WFInput"]) == [params[31]["UUID"]]
    (url,) = params[38]["WFURLActionURL"]
    assert token_parts(url)[0] == base + "\ufffc"
    assert outputs(url) == [params[37]["UUID"]]
    assert params[39]["WFInput"]["Value"]["OutputUUID"] == params[38]["UUID"]


@pytest.mark.skipif(not shutil.which("swift"), reason="Requires Apple Foundation")
def test_apple_filters_accept_unicode_and_reject_stale_or_control_text():
    def patterns(service):
        args = [
            a["WFWorkflowActionParameters"]
            for a in workflow(service)["WFWorkflowActions"]
        ]
        assert args[16]["WFReplaceTextFind"] == args[31]["WFReplaceTextFind"]
        assert (
            args[17]["WFMatchTextCaseSensitive"]
            and args[32]["WFMatchTextCaseSensitive"]
        )
        return [
            args[16]["WFReplaceTextFind"],
            args[17]["WFMatchTextPattern"],
            args[32]["WFMatchTextPattern"],
        ]

    regexes = patterns("Instagram")
    assert all(patterns(s) == regexes for s in DESTINATIONS)
    samples = [
        [
            "  café  🍿 #cine C++ & X?/%25= 🧑🏽‍💻  ",
            "café  🍿 #cine C++ & X?/%25= 🧑🏽‍💻",
        ],
        ["\u00a0música\u3000", "música"],
        ["「ロボット」", "「ロボット」"],
        ["🙂" * 200, "🙂" * 200],
        ["🙂" * 201, None],
        ["a" * 201, None],
        ["\u00a0  ", None],
        ["\tfoo", None],
        ["x\n", None],
        ["x\x7f", None],
        ["\x85a", None],
        ["\x00", None],
        ["", None],
        ["a\u2028b", "a\u2028b"],
        ["#", "#"],
    ]
    # Use the ICU regular expressions built into the same Foundation family as iOS.
    program = """
        import Foundation
        let trim = try NSRegularExpression(pattern: CommandLine.arguments[1])
        let valid = try NSRegularExpression(pattern: CommandLine.arguments[2])
        let same = try NSRegularExpression(pattern: CommandLine.arguments[3])
        let examples = try JSONDecoder().decode([[String?]].self, from: Data(CommandLine.arguments[4].utf8))
        func range(_ s: String) -> NSRange { NSRange(s.startIndex..<s.endIndex, in: s) }
        func matches(_ re: NSRegularExpression, _ s: String) -> Bool {
            re.firstMatch(in:s,range:range(s))?.range == range(s)
        }
        for sample in examples {
            let raw=sample[0]!
            let text=trim.stringByReplacingMatches(in:raw,range:range(raw),withTemplate:"")
            let result=matches(valid,text) ? text : nil
            guard result == sample[1] else { exit(1) }
            if let q=result {
                guard matches(same,q+"\\n"+q), !matches(same,q+"\\n"+q+"!"),
                      !matches(same,q+"\\n"+q+"\\n") else { exit(2) }
            }
        }
        guard !matches(same,"FOO\\nfoo") else { exit(3) }
    """
    subprocess.run(
        ["swift", "-", *regexes, json.dumps(samples)],
        input=program,
        text=True,
        check=True,
    )

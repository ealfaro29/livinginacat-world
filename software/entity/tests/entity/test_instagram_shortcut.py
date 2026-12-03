import json
import plistlib
import shutil
import subprocess
from pathlib import Path

import pytest

SOURCE = Path(__file__).resolve().parents[2] / "remote/shortcuts/Entity Instagram.wflow"


def test_only_the_verified_clipboard_reaches_the_native_profile():
    workflow = plistlib.loads(SOURCE.read_bytes())
    assert workflow["WFWorkflowName"] == "Entity Instagram"
    assert workflow["WFWorkflowHasShortcutInputVariables"] is True
    assert workflow["WFWorkflowInputContentItemClasses"] == ["WFStringContentItem"]
    steps = workflow["WFWorkflowActions"]
    assert [
        s["WFWorkflowActionIdentifier"].removeprefix("is.workflow.actions.")
        for s in steps
    ] == [
        "conditional",
        "gettext",
        "conditional",
        "ask",
        "conditional",
        "text.match",
        "conditional",
        "gettext",
        "setclipboard",
        "getclipboard",
        "gettext",
        "text.match",
        "conditional",
        "url",
        "openurl",
        "conditional",
        "alert",
        "conditional",
        "conditional",
        "alert",
        "conditional",
    ]
    params = [s["WFWorkflowActionParameters"] for s in steps]

    def text_parts(token):
        data = token["Value"]
        attachments = data["attachmentsByRange"]
        parts = [
            attachments["{" + str(i) + ", 1}"]
            for i, c in enumerate(data["string"])
            if c == "\ufffc"
        ]
        assert len(parts) == len(attachments)
        return data["string"], parts

    def output_numbers(token):
        return [ref["OutputUUID"] for ref in text_parts(token)[1]]

    for first, middle, last in [(0, 2, 4), (6, 18, 20), (12, 15, 17)]:
        group = [params[i] for i in (first, middle, last)]
        assert [p["WFControlFlowMode"] for p in group] == [0, 1, 2]
        assert len({p["GroupingIdentifier"] for p in group}) == 1
        assert group[0]["WFCondition"] == 100
    assert params[0]["WFInput"]["Variable"]["Value"] == {"Type": "ExtensionInput"}
    assert text_parts(params[1]["WFTextActionText"])[1] == [{"Type": "ExtensionInput"}]
    assert params[3]["WFInputType"] == "Text"
    assert params[3]["WFAllowsMultilineText"] is False
    assert (
        "Pegá" in params[3]["WFAskActionPrompt"]
        and "Paste" in params[3]["WFAskActionPrompt"]
    )
    assert output_numbers(params[5]["text"]) == [params[4]["UUID"]]
    assert params[6]["WFInput"]["Variable"]["Value"]["OutputUUID"] == params[5]["UUID"]
    assert output_numbers(params[7]["WFTextActionText"]) == [params[5]["UUID"]]
    assert params[8]["WFLocalOnly"] is True
    assert params[8]["WFInput"]["Value"]["OutputUUID"] == params[7]["UUID"]
    assert output_numbers(params[10]["WFTextActionText"]) == [params[9]["UUID"]]
    assert text_parts(params[11]["text"])[0] == "\ufffc\n\ufffc"
    assert output_numbers(params[11]["text"]) == [params[7]["UUID"], params[10]["UUID"]]
    assert (
        params[12]["WFInput"]["Variable"]["Value"]["OutputUUID"] == params[11]["UUID"]
    )
    (url,) = params[13]["WFURLActionURL"]
    assert text_parts(url)[0] == "instagram://user?username=\ufffc"
    assert output_numbers(url) == [params[10]["UUID"]]
    assert params[14]["WFInput"]["Value"]["OutputUUID"] == params[13]["UUID"]
    assert all(" / " in params[i]["WFAlertActionMessage"] for i in (16, 19))


@pytest.mark.skipif(not shutil.which("swift"), reason="Requires Apple Foundation")
def test_native_handle_validation_and_exact_clipboard_match():
    actions = plistlib.loads(SOURCE.read_bytes())["WFWorkflowActions"]
    filters = [
        a["WFWorkflowActionParameters"]
        for a in actions
        if a["WFWorkflowActionIdentifier"] == "is.workflow.actions.text.match"
    ]
    assert all(f["WFMatchTextCaseSensitive"] is True for f in filters)
    handle, clipboard = [f["WFMatchTextPattern"] for f in filters]
    longest = "a" * 30
    handle_cases = [
        ("@chatgptricks", "chatgptricks"),
        ("chatgptricks", "chatgptricks"),
        ("@C.r_1", "C.r_1"),
        (longest, longest),
        ("a", "a"),
        *[
            (bad, None)
            for bad in [
                "@" + longest + "a",
                "@@bad",
                "",
                "@",
                "@user ",
                "two words",
                "friend@foo",
                "@foo/bar",
                "@hola\n",
                "①",
                "K",
                "él",
                "@n&ext=1",
                "@foo%2Fbar",
                "https://www.instagram.com/a",
                "a\0",
                "foo\r\nbar",
            ]
        ],
    ]
    clipboard_cases = [
        ("C.r_1\nC.r_1", "C.r_1\nC.r_1"),
        ("a\na", "a\na"),
        *[
            (bad, None)
            for bad in [
                "a\nb",
                "a\nA",
                "foo\nfoo\n",
                "foo\nfoo/bar",
                "A\nＡ",
                "x\nx&key=2",
                "a\n",
                "@foo\n@foo",
            ]
        ],
    ]
    script = """
        import Foundation
        for i in [1, 3] {
            let regex = try NSRegularExpression(pattern: CommandLine.arguments[i])
            let cases = try JSONDecoder().decode([[String?]].self,
                from: Data(CommandLine.arguments[i + 1].utf8))
            for sample in cases {
                let text = sample[0]! as NSString
                let range = NSRange(location: 0, length: text.length)
                let result = regex.firstMatch(in: text as String, range: range)
                let extracted = result.map { text.substring(with: $0.range) }
                guard extracted == sample[1] else { exit(1) }
            }
        }
    """
    subprocess.run(
        [
            "swift",
            "-",
            handle,
            json.dumps(handle_cases),
            clipboard,
            json.dumps(clipboard_cases),
        ],
        input=script,
        text=True,
        check=True,
    )

"""Check the editable iPhone shortcut and its downloadable signed copy."""

import json
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REMOTE = Path(__file__).resolve().parents[2] / "remote"
SOURCE = REMOTE / "shortcuts/Entity Safari.wflow"


def test_only_the_validated_text_reaches_safari():
    workflow = plistlib.loads(SOURCE.read_bytes())
    assert workflow["WFWorkflowName"] == "Entity Safari"
    assert workflow["WFWorkflowInputContentItemClasses"] == ["WFStringContentItem"]
    assert workflow["WFWorkflowHasShortcutInputVariables"] is True
    actions = workflow["WFWorkflowActions"]
    assert [
        step["WFWorkflowActionIdentifier"].rsplit(".", 1)[1] for step in actions
    ] == [
        "conditional",
        "gettext",
        "conditional",
        "ask",
        "conditional",
        "replace",
        "replace",
        "match",
        "conditional",
        "url",
        "CreateNewTab",
        "LoadURLInTab",
        "conditional",
        "alert",
        "conditional",
    ]
    params = [step["WFWorkflowActionParameters"] for step in actions]
    for first, otherwise, end in [(0, 2, 4), (8, 12, 14)]:
        branches = [params[i] for i in (first, otherwise, end)]
        assert [p["WFControlFlowMode"] for p in branches] == [0, 1, 2]
        assert len({p["GroupingIdentifier"] for p in branches}) == 1
        assert branches[0]["WFCondition"] == 100  # has any value

    def text_variable(token):
        value = token["Value"]
        assert value["string"] == "\ufffc"
        return value["attachmentsByRange"]["{0, 1}"]

    assert params[0]["WFInput"]["Variable"]["Value"] == {"Type": "ExtensionInput"}
    assert text_variable(params[1]["WFTextActionText"]) == {"Type": "ExtensionInput"}
    assert params[3]["WFInputType"] == "Text"
    assert params[3]["WFAllowsMultilineText"] is False
    assert text_variable(params[5]["WFInput"])["OutputUUID"] == params[4]["UUID"]
    assert text_variable(params[6]["WFInput"])["OutputUUID"] == params[5]["UUID"]
    assert all(params[idx]["WFReplaceTextRegularExpression"] for idx in (5, 6))
    candidate = text_variable(params[7]["text"])
    assert candidate["OutputUUID"] == params[6]["UUID"]
    assert params[8]["WFInput"]["Variable"]["Value"]["OutputUUID"] == params[7]["UUID"]
    assert [text_variable(url) for url in params[9]["WFURLActionURL"]] == [candidate]
    assert params[11]["url"]["Value"]["OutputUUID"] == params[9]["UUID"]
    assert params[11]["tab"]["Value"]["OutputUUID"] == params[10]["UUID"]
    for idx in (10, 11):
        descriptor = params[idx]["AppIntentDescriptor"]
        assert descriptor["BundleIdentifier"] == "com.apple.mobilesafari"
        assert actions[idx]["WFWorkflowActionIdentifier"] == (
            "com.apple.mobilesafari." + descriptor["AppIntentIdentifier"]
        )


@pytest.mark.skipif(
    not shutil.which("swift"), reason="Requires Foundation and the Swift interpreter"
)
def test_url_filter_with_apple_regular_expression():
    actions = plistlib.loads(SOURCE.read_bytes())["WFWorkflowActions"]
    trim, prefix, validation = (
        actions[i]["WFWorkflowActionParameters"] for i in (5, 6, 7)
    )
    patterns = [
        (p["WFReplaceTextFind"], p["WFReplaceTextReplace"]) for p in (trim, prefix)
    ]
    pattern = validation["WFMatchTextPattern"]
    samples = {
        "https://example.org/path?q=a%20b&next=https%3A%2F%2Fexample.net#anchor": True,
        "http://192.0.2.1:8080": True,
        "HTTPS://ejemplo.com/niño": True,
        "https://[2001:db8::1]/": True,
        "": False,
        "example.org": True,
        "//example.org": True,
        "file:///etc/test": False,
        "javascript:alert(1)": False,
        "shortcuts://run-shortcut?name=Anything": False,
        "https://": False,
        "https://?x=1": False,
        "https://user:password@example.org": False,
        "https://example.org/ https://example.net/": False,
        "https://example.org/\nhttps://example.net/": False,
        "https://example.org/\n": False,
        "https://example.org/\x00": False,
        "https://example.org/\\path": False,
        "mailto:user@example.com": False,
        "ftp://example.org": False,
        "a b.com": False,
    }
    normalized = {
        "sentientdash.app": "https://sentientdash.app",
        "  www.ejemplo.cr/A%2FB?q=uno&tema=niño#parte  ": "https://www.ejemplo.cr/A%2FB?q=uno&tema=niño#parte",
        "café.example": "https://café.example",
        "//example.org/path": "https://example.org/path",
        "localhost:8080/app": "https://localhost:8080/app",
        "[2001:db8::1]/page": "https://[2001:db8::1]/page",
        "HTTP://example.org": "HTTP://example.org",
        "https://example.org/http://x": "https://example.org/http://x",
    }
    program = """
        import Foundation
        let regex = try NSRegularExpression(pattern: CommandLine.arguments[1])
        let cases = try JSONDecoder().decode(
            [String: Bool].self, from: Data(CommandLine.arguments[2].utf8)
        )
        let replaces = try JSONDecoder().decode([[String]].self, from: Data(CommandLine.arguments[3].utf8))
        func normalize(_ raw: String) throws -> String {
            try replaces.reduce(raw) { current, step in
                let expr = try NSRegularExpression(pattern: step[0])
                return expr.stringByReplacingMatches(in: current, range: NSRange(current.startIndex..<current.endIndex, in: current), withTemplate: step[1])
            }
        }
        let normalized = try JSONDecoder().decode([String: String].self, from: Data(CommandLine.arguments[4].utf8))
        for (raw, expected) in normalized {
            let url = try normalize(raw)
            if url != expected || regex.firstMatch(in: url, range: NSRange(url.startIndex..<url.endIndex, in: url)) == nil { exit(1) }
        }
        for (raw, expected) in cases {
            let url = try normalize(raw)
            let range = NSRange(url.startIndex..<url.endIndex, in: url)
            let result = regex.firstMatch(in: url, range: range)
            if (result?.range == range) != expected { exit(1) }
        }
    """
    subprocess.run(
        [
            "swift",
            "-",
            pattern,
            json.dumps(samples),
            json.dumps(patterns),
            json.dumps(normalized),
        ],
        input=program,
        text=True,
        check=True,
    )


@pytest.mark.skipif(
    sys.platform != "darwin",
    reason="Verifies the Apple signed archive with macOS tools",
)
@pytest.mark.parametrize(
    "name",
    [
        "Safari",
        "Instagram",
        "Instagram Search",
        "YouTube Search",
        "X Search",
        "Clean Photos",
    ],
)
def test_signed_shortcut_matches_the_source(tmp_path, name):
    slug = name.lower().replace(" ", "-")
    download = REMOTE / f"pages/site/ui/entity-{slug}.shortcut"
    editable = REMOTE / f"shortcuts/Entity {name}.wflow"
    package = download.read_bytes()
    assert package[:8] == b"AEA1\0\0\0\0"  # Unencrypted archive signed with ECDSA.
    metadata_size = int.from_bytes(package[8:12], "little")
    metadata = plistlib.loads(package[12 : 12 + metadata_size])
    certificates = []
    for i, certificate in enumerate(metadata["SigningCertificateChain"]):
        cert = tmp_path / f"cert-{i}.der"
        cert.write_bytes(certificate)
        certificates.extend(["-c", str(cert)])
    subprocess.run(
        ["security", "verify-cert", "-L", "-q", "-N", *certificates], check=True
    )
    key = tmp_path / "public.pem"
    subprocess.run(
        [
            "openssl",
            "x509",
            "-inform",
            "DER",
            "-in",
            certificates[1],
            "-noout",
            "-pubkey",
            "-out",
            key,
        ],
        check=True,
    )
    archive = tmp_path / "shortcut.aar"
    subprocess.run(
        ["aea", "decrypt", "-i", download, "-o", archive, "-sign-pub", key], check=True
    )
    members = subprocess.check_output(["aa", "list", "-i", archive], text=True).split()
    assert members == ["Shortcut.wflow"]
    subprocess.run(["aa", "extract", "-i", archive, "-d", tmp_path], check=True)
    signed = plistlib.loads((tmp_path / "Shortcut.wflow").read_bytes())
    source = plistlib.loads(editable.read_bytes())
    for field in (
        "WFWorkflowActions",
        "WFWorkflowIcon",
        "WFWorkflowInputContentItemClasses",
        "WFWorkflowHasShortcutInputVariables",
        "WFWorkflowTypes",
    ):
        assert source[field] == signed[field]

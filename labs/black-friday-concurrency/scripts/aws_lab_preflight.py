"""Local-only preflight: no AWS API calls or credential inspection."""
import re
import shutil
import subprocess
import sys

TOOLS = {
    "aws": (["--version"], r"aws-cli/2\."),
    "terraform": (["version"], r"Terraform v1\.(?:9|[1-9][0-9]+)\."),
    "java": (["-version"], r'version "25(?:[.+-]|")'),
    "session-manager-plugin": (["--version"], r"\d+\.\d+"),
    "git": (["--version"], r"git version"),
    "ss": (["-V"], r"ss utility"),
    "bash": (["--version"], r"GNU bash"),
}


def doctor():
    failed = []
    print(f"python {sys.version.split()[0]}")
    if sys.version_info < (3, 10):
        failed.append("python")
    for tool, (args, expected) in TOOLS.items():
        if not shutil.which(tool):
            print(f"{tool}: MISSING")
            failed.append(tool)
            continue
        try:
            result = subprocess.run([tool, *args], stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, text=True, timeout=15, check=False)
            output = result.stdout.strip()
            first = output.splitlines()[0] if output else "(no version)"
            ok = result.returncode == 0 and bool(re.search(expected, output))
            print(f"{tool}: {'OK' if ok else 'CHECK'} {first}")
            if not ok:
                failed.append(tool)
        except (OSError, subprocess.SubprocessError):
            print(f"{tool}: CHECK")
            failed.append(tool)
    print("LOCAL_PREFLIGHT " + ("FAILED " + ",".join(failed) if failed else "OK"))
    print("AWS identity, permissions and billing not checked")
    return 1 if failed else 0

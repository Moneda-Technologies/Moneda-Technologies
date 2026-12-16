"""Release gates/transport integrity. No Docker, SSH, app or DB execution."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[2]
spec=importlib.util.spec_from_file_location("moneda_release",ROOT/"scripts/release.py")
release=importlib.util.module_from_spec(spec);spec.loader.exec_module(release)
SHA="a"*40

class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        for name in release.FILES:(self.root/name).write_text("isolated fixture")
    def manifest(self):
        with patch.object(release.subprocess,"check_output",return_value="sha256:"+"b"*64):
            return release.manifest(self.root,SHA)
    def test_full_commit_only(self):
        for value in ("main","HEAD","abc","A"*40,"a"*39,"$(bad)",None):
            with self.subTest(value=value),self.assertRaises(ValueError):release.sha(value)
        self.assertEqual(release.sha(SHA),SHA)
    def test_audit_gate_checker_rejects_unverified_evidence(self):
        path=self.root/'gates.json'
        path.write_text(json.dumps({'schema_version':1,'gates':{k:{'status':'NOT_VERIFIED','evidence':None} for k in release.GATES}}))
        with self.assertRaisesRegex(ValueError,"not verified"):
            release.gates(path)
    def test_gate_requires_real_evidence_path_not_checkbox(self):
        path=self.root/"gates.json"
        data={"schema_version":1,"gates":{k:{"status":"PASS","evidence":"missing.md"} for k in release.GATES}}
        path.write_text(json.dumps(data))
        with self.assertRaises(ValueError):release.gates(path)
        for value in data['gates'].values():value['evidence']='../escape.md'
        path.write_text(json.dumps(data))
        with self.assertRaises(ValueError):release.gates(path)
    def test_manifest_verifies_exact_source_and_bytes(self):
        self.manifest()
        self.assertEqual(release.verify(self.root,SHA)['source_sha'],SHA)
        with self.assertRaises(ValueError):release.verify(self.root,'c'*40)
    def test_each_transferred_file_tamper_is_rejected(self):
        for name in release.FILES:
            with self.subTest(name=name):
                self.manifest();path=self.root/name;original=path.read_bytes()
                path.write_bytes(original+b'tampered')
                with self.assertRaises(ValueError):release.verify(self.root,SHA)
                path.write_bytes(original)
    def test_unexpected_manifest_path_and_wrong_image_rejected(self):
        data=self.manifest();data['files']['../outside']='bad'
        (self.root/'manifest.json').write_text(json.dumps(data))
        with self.assertRaises(ValueError):release.verify(self.root,SHA)
        data=self.manifest();data['images']['backend']['tag']='latest'
        (self.root/'manifest.json').write_text(json.dumps(data))
        with self.assertRaises(ValueError):release.verify(self.root,SHA)
    def test_manual_workflow_has_no_automatic_deployment_path(self):
        # Structural guard alongside actionlint/PyYAML checks; no workflow execution.
        text=(ROOT/'.github/workflows/deploy.yml').read_text()
        self.assertIn('workflow_dispatch:',text)
        self.assertNotIn('  push:',text);self.assertNotIn('  pull_request:',text)
        self.assertIn('environment: production',text)
        self.assertIn('cancel-in-progress: false',text)
        self.assertNotIn('release-gates:',text)
        self.assertNotIn('scripts/release.py gates',text)
        self.assertIn('  production:\n    needs: validate\n',text)
        self.assertIn("vars.PRODUCTION_DEPLOYMENT_ENABLED == 'true'",text)
    def test_only_the_production_runner_moves_to_windows(self):
        deploy = (ROOT / ".github/workflows/deploy.yml").read_text()
        validation, production = deploy.split("  production:\n", 1)
        ci = (ROOT / ".github/workflows/ci.yml").read_text()
        self.assertIn("uses: ./.github/workflows/ci.yml", validation)
        self.assertNotIn("runs-on:", validation)
        self.assertIn("  validate:\n    runs-on: ubuntu-latest", ci)
        self.assertNotIn("windows-2025", ci)
        self.assertEqual(deploy.count("runs-on: windows-2025"), 1)
        self.assertIn("runs-on: windows-2025", production)
        self.assertIn("actions/setup-python@", production)
        self.assertIn("ssh.exe, scp.exe, ssh-keygen.exe", production)

    def test_windows_job_verifies_and_transfers_the_exact_ci_artifact(self):
        deploy = (ROOT / ".github/workflows/deploy.yml").read_text()
        required_in_order = (
            "name: ${{ needs.validate.outputs.artifact_name }}",
            "Get-FileHash -LiteralPath 'bundle/manifest.json' -Algorithm SHA256",
            "$actualHash -cne $env:MANIFEST_HASH",
            'hashlib.file_digest(stream, "sha256").hexdigest() != files[name]',
            "python bundle/release.py verify bundle $env:SOURCE_SHA",
            "$manifest.files.Keys",
            'scp.exe -P 22 @options @bundleFiles "${target}:$release/"',
        )
        offset = 0
        for guard in required_in_order:
            with self.subTest(guard=guard):
                offset = deploy.index(guard, offset) + len(guard)
        self.assertIn('!= {*files, "manifest.json"}', deploy)
        self.assertIn("$bundleFiles = @('bundle/manifest.json') +", deploy)
        self.assertNotIn("bundle/*", deploy)
        for output in ("manifest_hash", "source_sha"):
            self.assertIn(f"${{{{ needs.validate.outputs.{output} }}}}", deploy)

    def test_windows_transport_requires_the_existing_pinned_public_endpoint(self):
        deploy = (ROOT / ".github/workflows/deploy.yml").read_text()
        for secret in ("VPS_HOST", "VPS_USER", "VPS_SSH_KEY", "VPS_KNOWN_HOSTS"):
            self.assertIn(f"${{{{ secrets.{secret} }}}}", deploy)
        self.assertIn('$target = "$env:VPS_USER@$env:VPS_HOST"', deploy)
        self.assertIn("ssh-keygen.exe -F $env:VPS_HOST -f $knownHosts", deploy)
        self.assertEqual(deploy.count("ssh.exe -p 22 @options $target"), 2)
        self.assertEqual(deploy.count("scp.exe -P 22 @options @bundleFiles"), 1)
        self.assertIn("'StrictHostKeyChecking=yes'", deploy)
        self.assertIn("'GlobalKnownHostsFile=none'", deploy)
        self.assertIn("'PreferredAuthentications=publickey'", deploy)
        self.assertIn("'UserKnownHostsFile=", deploy)
        self.assertIn("vars.VPS_COMPOSE_PROJECT", deploy)
        self.assertIn('"/opt/apps/moneda/calculator/releases/$env:SOURCE_SHA-$env:GITHUB_RUN_ID-$env:GITHUB_RUN_ATTEMPT"', deploy)
        self.assertIn("test -d /opt/apps/moneda/calculator/releases && mkdir '$release'", deploy)
        self.assertIn("bash '$release/deploy.sh' '$release' '$env:SOURCE_SHA' '$env:MANIFEST_HASH' '$env:COMPOSE_PROJECT'", deploy)
        self.assertNotRegex(deploy.lower(), r"tailscale|ssh-keyscan|stricthostkeychecking=(?:no|accept-new)|userknownhostsfile=(?:nul|none)")
        # Neither native client may be invoked without the shared strict options and explicit endpoint.
        lines = deploy.splitlines()
        for line in lines:
            if line.strip().startswith(("ssh.exe ", "scp.exe ")):
                self.assertIn("@options", line)
                self.assertIn("$target", line.strip().replace("${target}", "$target"))

    def test_windows_credentials_are_private_and_removed_after_transport(self):
        deploy = (ROOT / ".github/workflows/deploy.yml").read_text()
        transport, cleanup = deploy.split("          finally {", 1)
        self.assertIn("$env:RUNNER_TEMP", transport)
        self.assertIn("try {", transport)
        self.assertLess(transport.index("Set-Acl -LiteralPath $keydir"), transport.index("::WriteAllText($key,"))
        self.assertIn("SetAccessRuleProtection($true, $false)", transport)
        self.assertIn("UTF8Encoding]::new($false)", transport)
        self.assertIn("foreach ($path in @($key, $knownHosts))", cleanup)
        self.assertIn("Remove-Item -LiteralPath $path", cleanup)
        self.assertIn("Remove-Item -LiteralPath $keydir", cleanup)

    def test_server_path_never_builds_or_resolves_branch(self):
        text=(ROOT/'deploy.sh').read_text()
        for unsafe in ('git fetch','git reset','compose build','origin/main'):
            self.assertNotIn(unsafe,text)
        self.assertIn('--no-build --pull never --no-deps',text)
        self.assertIn('flock -n',text)
        self.assertIn('previous-images.json',text)
        self.assertNotIn('Release gates remain blocked',text)
        self.assertNotIn('"$bundle/release-gates.json"',text)
        for guard in ('[0-9a-f]{40}', 'sha256sum --check --status', 'verify "$bundle" "$commit"',
                      'docker volume inspect', 'docker network inspect', 'Existing target service missing',
                      'Loaded image differs', 'Artifact platform differs', 'Running image mismatch',
                      '127.0.0.1:5005/health', '127.0.0.1:3005/login'):
            with self.subTest(guard=guard):
                self.assertIn(guard,text)

if __name__=='__main__':unittest.main()

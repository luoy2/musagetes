"""What cloud/ says about rights and keys, and its scripts against a played `aws`, `ssh`, `vercel` and `dig`. Nothing leaves this computer. Run with .venv/bin/python -m unittest test_cloud"""
import json, os, re, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
HERE = Path(__file__).resolve().parent; STACK = (HERE / "cloud/stack.yaml").read_text(); EXAMPLE = (HERE / "cloud/settings.example.json").read_text()
PARTS = dict(re.findall(r"^  (\w+):.*\n((?:(?:    .*)?\n)+)", STACK.partition("\nResources:\n")[2].partition("\nOutputs:\n")[0], re.M))
def keys(part): return set(re.findall(r"parameter/musagetes/([\w/*-]+)", PARTS[part]))
# Answers whole, as Amazon does; `--query` is done here as the real one does it. what.json: {"service operation": [an answer for each call, the last one again and again]}; {"error": …} fails.
PLAY = """#!%s
import json, os, sys; from pathlib import Path; import jmespath
d = Path(os.environ["PLAY"]); a = sys.argv[1:]; me = Path(sys.argv[0]).name; o = {k: a[i + 1] for i, k in enumerate(a[:-1]) if k.startswith("--")}; body = o.get("--cli-input-json")
with open(d / "log", "a") as f: f.write(json.dumps([me, *a, *([json.loads(Path(body[7:]).read_text())] if body else [])]) + "\\n")
if me == "ssh" and "mktemp" in a: print("/far")
if me == "vercel" and (d / "vercel fails").exists(): sys.exit(1)
if me == "vercel": (d / "token").write_text(os.environ.get("VERCEL_TOKEN", "")); (d / "pages").write_text(Path(a[1], "index.html").read_text())
if me == "dig": print((d / "caa").read_text() if (d / "caa").exists() else "", end="")
if me != "aws": sys.exit(0)
what = json.loads((d / "what.json").read_text()); n = " ".join(a[:3] if a[1] == "wait" else a[:2]); had = what.get(n, [{}]); r = had[0]
if len(had) > 1: what[n] = had[1:]; (d / "what.json").write_text(json.dumps(what))
if "error" in r: sys.exit(r["error"])
r = jmespath.search(o["--query"], r) if "--query" in o else r; t = lambda x: "None" if x is None else str(x)
print(json.dumps(r) if o.get("--output") != "text" else "\\n".join("\\t".join(map(t, x)) if isinstance(x, list) else t(x) for x in r) if isinstance(r, list) and any(isinstance(x, list) for x in r) else "\\t".join(map(t, r)) if isinstance(r, list) else t(r))
"""
class Template(unittest.TestCase):
    def test_every_name_and_mark_is_ours(self):
        self.assertEqual(len(PARTS), len(re.findall(r"^    Type: AWS::", STACK, re.M)))
        for n in re.findall(r"^      (?:RoleName|GroupName|Name|ClusterName|ServiceName|RepositoryName|Family|LogGroupName): (\S+)", STACK, re.M): self.assertRegex(n, "^/?musagetes")
        bare = {n for n, p in PARTS.items() if "Key: project, Value: musagetes" not in p}; self.assertEqual(bare, {"GatewayInNetwork", "RouteOut", "RoutesOfA", "RoutesOfB", "Https"})            # these can carry none, or hang on one that does
        self.assertNotRegex(STACK, r"\b\d{12}\b|AKIA|route53"); self.assertIn("PropagateTags: SERVICE", PARTS["Service"])                      # what runs is marked like the service
    def test_the_administrator_is_for_setup_alone(self):
        for n in ("ServiceTask", "StartRole", "RunRole", "ReleaseRole"): self.assertFalse([k for k in keys(n) if k.startswith("setup") or "*" in k], n)
        self.assertEqual(keys("SetupStartRole"), {"setup/*", "backup-password"}); self.assertIn("setup/admin-password", keys("SetupTask")); self.assertIn("!GetAtt SetupStartRole.Arn", PARTS["SetupTask"]); self.assertNotIn("TaskRoleArn", PARTS["SetupTask"])
        self.assertEqual(keys("ServiceTask"), keys("StartRole")); self.assertEqual(keys("ReleaseRole"), {"settings"})
    def test_every_role_has_the_limit_and_the_program_one_bucket(self):
        for n in (roles := [n for n, p in PARTS.items() if "Type: AWS::IAM::Role" in p]): self.assertIn('PermissionsBoundary: !Sub "arn:aws:iam::${AWS::AccountId}:policy/musagetes-limit"', PARTS[n]); self.assertNotIn("ManagedPolicyArns", PARTS[n]); self.assertNotRegex(PARTS[n], r"RoleName: musagetes-setup\s*$")
        self.assertEqual(len(roles), 4); self.assertEqual(set(re.findall(r'"(\w+:\w+)"', PARTS["RunRole"])) - {"sts:AssumeRole"}, {"s3:GetObject", "s3:PutObject", "s3:DeleteObject", "s3:ListBucket"})
    def test_only_the_balancer_is_open_and_only_for_https(self):
        self.assertEqual(re.findall(r"FromPort: (\d+), ToPort: (\d+), (\w+): (.*?) }", STACK), [("443", "443", "CidrIp", "0.0.0.0/0"), ("58470", "58470", "SourceSecurityGroupId", "!Ref BalancerDoor")])
    def test_sound_is_kept_for_thirty_days(self): self.assertEqual(json.loads(EXAMPLE)["keep_sound"], "30d")
    def test_the_example_fits_the_program(self):
        import accounts, front, store
        c = json.loads(EXAMPLE); given = set(re.findall(r"Name: (\w+), ValueFrom", PARTS["ServiceTask"])); self.assertEqual({"MUSAGETES_SETTINGS", "MUSAGETES_DATABASE"} | set(re.findall(r'"printenv (\w+)"', EXAMPLE)), given)
        with mock.patch.dict(os.environ, {"MUSAGETES_SETTINGS": EXAMPLE}): self.assertEqual(accounts.uncapped(), []); self.assertTrue(front.split()); self.assertEqual(accounts.settings()["with"], "openid"); self.assertEqual(store.files.place(), c["files"]); self.assertEqual(front.welcome(), {"mcp": accounts.address() + "/mcp"})

class Scripts(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, self.d); (self.d / "bin").mkdir()
        for n in ("aws", "ssh", "vercel", "dig"): p = self.d / "bin" / n; p.write_text(PLAY % sys.executable); p.chmod(0o755)
    def go(self, script, *a, said="", ENV={}, **what):
        (self.d / "log").unlink(missing_ok=True); (self.d / "what.json").write_text(json.dumps({k.replace("__", " ").replace("_", "-"): v if isinstance(v, list) else [v] for k, v in what.items()}))
        r = subprocess.run([HERE / "cloud" / script, *a], input=said, capture_output=True, text=True, timeout=60, env={"PATH": f"{self.d / 'bin'}:{os.environ['PATH']}", "PLAY": str(self.d), "PAUSE": "0", "VERCEL_PROJECT": "prj_app", "VERCEL_SCOPE": "s", "VERCEL_TOKEN": "of the app", "HOME": str(self.d), "TMPDIR": str(self.d), **ENV})
        self.log = [json.loads(l) for l in (self.d / "log").read_text().splitlines()] if (self.d / "log").exists() else []; self.did = [" ".join(x[1:3]) if x[0] == "aws" else x[0] for x in self.log]; return r
    # ---------- release.sh ----------
    def release(self, **more):
        self.id = subprocess.run(["git", "rev-parse", "HEAD"], cwd=HERE, capture_output=True, text=True, check=True).stdout.strip(); net = {"awsvpcConfiguration": {"subnets": ["a"]}}; arn = lambda f, n: {"taskDefinition": {"taskDefinitionArn": f"arn:{f}:{n}"}}
        old = lambda f: {"taskDefinition": {"taskDefinitionArn": f"arn:{f}:1", "revision": 1, "status": "ACTIVE", "requiresAttributes": [], "compatibilities": [], "registeredAt": 1, "registeredBy": "x", "family": f, "cpu": "512", "containerDefinitions": [{"name": f, "image": "1.dkr/musagetes:before", "secrets": [{"name": "K"}]}]}}
        return self.go("release.sh", **{"ecs__describe_services": [{"services": [{"networkConfiguration": net}]}, {"services": [{"taskDefinition": "arn:musagetes:2", "runningCount": 1}]}], "ssm__get_parameters": {"Parameters": [{"Value": EXAMPLE}]}, "ecs__describe_task_definition": [old("musagetes-setup"), old("musagetes")],
            "ecs__register_task_definition": [arn("musagetes-setup", 2), arn("musagetes", 2)], "ecs__run_task": {"tasks": [{"taskArn": "arn:task/musagetes/77"}], "failures": []}, "ecs__describe_tasks": {"tasks": [{"stoppedReason": "it ended", "containers": [{"exitCode": 0}]}]}, "logs__get_log_events": {"events": [{"message": "the database is ready"}]}, **more})
    def test_a_release_goes_tables_pages_service(self):
        r = self.release(); self.assertEqual((r.returncode, r.stderr), (0, "")); self.assertIn("the database is ready", r.stdout)
        order = ["ecs run-task", "ecs wait", "vercel", "ecs update-service", "ecs wait"]; self.assertEqual([x for x in self.did if x in order], order)
        new = [x[-1] for x in self.log if x[1:3] == ["ecs", "register-task-definition"]]; self.assertEqual(new, [{"family": f, "cpu": "512", "containerDefinitions": [{"name": f, "image": f"1.dkr/musagetes:{self.id}", "secrets": [{"name": "K"}]}]} for f in ("musagetes-setup", "musagetes")])
        up = next(x for x in self.log if x[2] == "update-service"); self.assertIn("arn:musagetes:2", up); self.assertIn("https://api.example.org", (self.d / "pages").read_text()); self.assertEqual([p.name for p in self.d.iterdir() if p.is_dir()], ["bin"])
    def test_a_release_stops_at_the_first_failure(self):
        ended = lambda code: {"tasks": [{"stoppedReason": "it ended", "containers": [{"exitCode": code}]}]}
        for last, why, more in (("ecr describe-images", "no image", {"ecr__describe_images": {"error": "ImageNotFoundException"}}), ("ecs run-task", "did not start", {"ecs__run_task": {"tasks": [], "failures": [{"reason": "RESOURCE:ENI"}]}}), ("ecs wait", "timed out", {"ecs__wait__tasks_stopped": {"error": "timed out"}}),
                ("logs get-log-events", "setup: 1", {"ecs__describe_tasks": ended(1)}), ("logs get-log-events", "setup: None", {"ecs__describe_tasks": ended(None)}), ("ecs register-task-definition", "refused", {"ecs__register_task_definition": {"error": "refused"}})):
            with self.subTest(why): r = self.release(**more); self.assertEqual(r.returncode, 1); self.assertIn(why, r.stderr); self.assertEqual(self.did[-1], last); self.assertNotIn("vercel", self.did)
        (self.d / "vercel fails").touch(); r = self.release(); self.assertEqual((r.returncode, self.did[-1]), (1, "vercel")); (self.d / "vercel fails").unlink()
        r = self.release(ecs__describe_services=[{"services": [{"networkConfiguration": {}}]}, {"services": [{"taskDefinition": "arn:musagetes:1", "runningCount": 1}]}]); self.assertEqual(r.returncode, 1); self.assertIn("did not start, this runs: arn:musagetes:1", r.stderr)       # ECS went back by itself
    # ---------- site.sh ----------
    def test_the_home_page_goes_only_where_somebody_sends_it(self):
        has = {"ssm__get_parameters": {"Parameters": [{"Value": EXAMPLE}]}}; go = lambda *a, site="prj_home", ENV={}, **more: self.go("site.sh", *a, **{**has, **more}, ENV={"VERCEL_SITE": site, "VERCEL_SITE_TOKEN": "of the home page", **ENV})
        r = go("HEAD", str(self.d / "read")); self.assertEqual((r.returncode, r.stderr), (0, "")); self.assertNotIn("vercel", self.did); self.assertIn("support@example.org", (self.d / "read/privacy.html").read_text()); self.assertEqual(go("HEAD", str(self.d / "read")).returncode, 1)
        r = go("HEAD"); self.assertEqual((r.returncode, r.stderr), (0, "")); v = next(x for x in self.log if x[0] == "vercel"); self.assertEqual(v[v.index("--project") + 1], "prj_home"); self.assertEqual((self.d / "token").read_text(), "of the home page"); self.assertFalse(Path(v[v.index("--global-config") + 1]).exists()); self.assertIn("https://api.example.org/mcp", (self.d / "pages").read_text())
        for why, a, more in (("the project of the app", ["HEAD"], {"site": "prj_app"}), ("VERCEL_PROJECT", ["HEAD"], {"ENV": {"VERCEL_PROJECT": ""}}), ("prj_…", ["HEAD"], {"site": "home"}), ("prj_…", ["HEAD"], {"ENV": {"VERCEL_PROJECT": "app"}}), ("VERCEL_SITE_TOKEN", ["HEAD"], {"ENV": {"VERCEL_SITE_TOKEN": ""}}), ("name no site", ["HEAD"], {"ssm__get_parameters": {"Parameters": [{"Value": "{}"}]}}), ("COMMIT", [], {})):
            with self.subTest(why): r = go(*a, **more); self.assertNotEqual(r.returncode, 0); self.assertIn(why, r.stdout + r.stderr); self.assertNotIn("vercel", self.did)
        self.release(); self.assertNotIn("prj_home", json.dumps(self.log)); self.assertEqual((self.d / "token").read_text(), "of the app")                       # a release leaves it alone
    def test_without_a_key_of_its_own_nothing_begins(self):
        for k, v in (("VERCEL_TOKEN", ""), ("VERCEL_PROJECT", ""), ("VERCEL_PROJECT", "app")):
            with self.subTest(k): r = self.release(ENV={k: v}); self.assertNotEqual(r.returncode, 0); self.assertIn(k, r.stderr); self.assertEqual(self.did, [])
    # ---------- stack.sh ----------
    def test_the_stack_begins_with_nothing_running_and_names_its_record(self):
        at = lambda s: {"Stacks": [{"StackStatus": s, "Outputs": [{"OutputKey": "Bucket", "OutputValue": "musagetes-x"}]}]}; cert = {"CertificateSummaryList": [{"DomainName": "api.example.org", "CertificateArn": "arn:c"}]}
        r = self.go("stack.sh", "example.org", "musagetes-x", cloudformation__describe_stacks=[{"error": "Stack with id musagetes does not exist"}, at("CREATE_IN_PROGRESS"), at("CREATE_IN_PROGRESS"), at("CREATE_COMPLETE")], acm__list_certificates=[{"CertificateSummaryList": []}, cert],
            acm__describe_certificate={"Certificate": {"DomainValidationOptions": [{"ResourceRecord": {"Name": "_a.api.example.org.", "Value": "_b.acm-validations.aws."}}]}})
        self.assertEqual((r.returncode, r.stderr), (0, "")); self.assertIn("vercel dns add example.org _a.api CNAME _b.acm-validations.aws.\n", r.stdout); self.assertIn("Bucket\tmusagetes-x", r.stdout)
        made = next(x for x in self.log if x[2] == "create-stack"); self.assertIn("ParameterKey=Tasks,ParameterValue=0", made); self.assertIn("Key=project,Value=musagetes", made)
    def test_a_change_leaves_version_and_number_alone(self):
        at = lambda s: {"Stacks": [{"StackStatus": s}]}; runs = {"ecs__describe_services": {"services": [{"desiredCount": 1, "taskDefinition": "arn:musagetes:7"}]}, "ecs__describe_task_definition": {"taskDefinition": {"containerDefinitions": [{"image": "1.dkr/musagetes:abc"}]}}}
        r = self.go("stack.sh", "example.org", "musagetes-x", cloudformation__describe_stacks=[at("CREATE_COMPLETE"), at("UPDATE_COMPLETE")], **runs); self.assertEqual(r.returncode, 0, r.stderr)
        up = next(x for x in self.log if x[2] == "update-stack"); self.assertIn("ParameterKey=Tasks,ParameterValue=1", up); self.assertIn("ParameterKey=Image,ParameterValue=abc", up); self.assertIn("arn:musagetes:7", next(x for x in self.log if x[2] == "describe-task-definition"))
        for why, more in (("AccessDenied", {"cloudformation__describe_stacks": {"error": "AccessDenied"}}), ("no answer", {"cloudformation__describe_stacks": at("CREATE_COMPLETE"), "ecs__describe_services": {"error": "no answer"}}), ("does not say", {"cloudformation__describe_stacks": at("CREATE_COMPLETE"), "ecs__describe_services": {"services": []}})):
            r = self.go("stack.sh", "example.org", "musagetes-x", **{**runs, **more}); self.assertNotEqual(r.returncode, 0); self.assertIn(why, r.stderr); self.assertFalse([x for x in self.did if "-stack" in x and "describe" not in x])           # nothing is changed on a guess
        (self.d / "caa").write_text('0 issue "letsencrypt.org"\n'); r = self.go("stack.sh", "example.org", "musagetes-x"); self.assertEqual((r.returncode, self.did), (1, ["dig"])); self.assertIn("amazon.com", r.stderr)
    # ---------- secrets.sh, image.sh ----------
    def test_keys_come_from_stdin_and_are_made_once(self):
        r = self.go("secrets.sh", "database", "pool.example", "ref", said="ad min'%\n", ssm__get_parameters={"Parameters": []}); self.assertEqual((r.returncode, r.stderr), (0, "")); p = {x[-1]["Name"].removeprefix("/musagetes/"): x[-1] for x in self.log if x[2] == "put-parameter"}
        made = {k for n in ("SetupTask", "ServiceTask") for k in keys(n)}; self.assertEqual(set(p), made - {"settings", "speech-key", "sign-in-secret"}); self.assertEqual(p["setup/admin-password"]["Value"], "ad min'%"); self.assertEqual(p["setup/admin"]["Value"], "postgres.ref")
        self.assertEqual(p["database"]["Value"], p["setup/database"]["Value"].replace("port=5432", "port=6543")); self.assertRegex(p["database"]["Value"], r"^host=pool.example port=6543 dbname=postgres user=musagetes_app.ref password=[0-9a-f]{48} sslmode=require$")
        for k in p: self.assertEqual(p[k]["Type"], "String" if k == "setup/admin" else "SecureString"); self.assertEqual(p[k]["Overwrite"], k.startswith("setup/admin")); self.assertNotIn(p[k]["Value"], r.stdout + json.dumps([x[:-1] for x in self.log if x[2] == "put-parameter"]))
        r = self.go("secrets.sh", "database", "pool.example", "ref", said="x\n", ssm__get_parameters={"Parameters": [{"Name": "/musagetes/seal-key"}]}); self.assertEqual(r.returncode, 1); self.assertNotIn("ssm put-parameter", self.did)
        for said in ("", EXAMPLE, "no json"): r = self.go("secrets.sh", "settings", said=said); self.assertNotEqual(r.returncode, 0); self.assertEqual(self.did, [])
        self.assertEqual(self.go("secrets.sh", "settings", said=re.sub("<.*?>", "x", EXAMPLE)).returncode, 0); self.assertEqual((self.log[0][-1]["Type"], json.loads(self.log[0][-1]["Value"])["files"]["bucket"]), ("String", "musagetes-x"))
        self.assertNotEqual(self.go("secrets.sh", "speech-key", said="\n").returncode, 0); self.assertEqual(self.did, [])
    def test_an_image_is_made_once_and_its_login_goes_again(self):
        who = {"sts__get_caller_identity": {"Account": "1"}}; self.assertEqual(self.go("image.sh", "linux", **who).returncode, 0); self.assertNotIn("ssh", self.did)
        r = self.go("image.sh", "linux", **who, ecr__describe_images={"error": "ImageNotFoundException"}); self.assertEqual(r.returncode, 0, r.stderr); far = [x[2] for x in self.log if x[0] == "ssh"]; self.assertTrue(any("--platform linux/arm64" in x for x in far)); self.assertIn("docker push 1.dkr.ecr.us-east-1.amazonaws.com/musagetes:", far[-2]); self.assertEqual(far[-1], "rm -rf /far")
        r = self.go("image.sh", "linux", **who, ecr__describe_images={"error": "AccessDenied"}); self.assertEqual(r.returncode, 1); self.assertNotIn("ssh", self.did)

if __name__ == "__main__": unittest.main()

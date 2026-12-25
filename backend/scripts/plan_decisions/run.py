"""Compile the production decision paths without app builds or external services."""
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import json
import os
import subprocess
import tempfile
from threading import Event, Thread

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
IOS = ROOT / "ios/WeightLossBetting"
ANDROID = ROOT / "android/app/src/main/java/com/weightloss/betting"
SWIFT = "/Library/Developer/CommandLineTools/usr/bin/swiftc"
calls = Counter()
reads = Counter()
new_list_sent = Event()


class Fixture(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def reply(self, value, status=200):
        data = json.dumps(value).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if "/users/guest/plans" in self.path:
            if self.path.endswith("?status=active"):
                self.reply([dict(id="current", status="active")])
                new_list_sent.set()
            else:
                assert new_list_sent.wait(5)
                self.reply([dict(id="old", status="waiting_double_check")])
        elif "me/progress" in self.path:
            pid = self.path.split("=")[-1]
            reads[pid] += 1
            if pid == "p14":
                self.reply({})  # successful read with no receipt
                return
            status = {"p1": "active", "p2": "cancelled", "p9": "rejected"}.get(pid,"waiting_double_check")
            self.reply({"plans":[dict(id="other" if pid == "p9" else pid, status=status, funds="released")]})
        else:
            pid = self.path.split("/")[-1]
            pending = pid in ("p10", "p11")
            self.reply(dict(id=pid, status="pending" if pending else "active" if pid=="p4" else "waiting_double_check",
                            creator_id="owner",participant_id=None if pending else "guest",bet_amount=7.25))

    def do_POST(self):
        pid, route = self.path.split("/")[-2:]
        calls[(pid,route)] += 1
        expected = "owner" if pid in ("p2", "p11", "p12") else "guest"
        assert self.headers.get("Authorization") == "Bearer "+expected
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length",0))) or b"{}")
        if pid == "p4":
            assert body == {"confirmation":True,"expected_status":"active"}
            self.reply(dict(plan_id=pid, status="cancelled",success=True,message="ok"))
        elif pid == "p2":
            self.close_connection = True  # no reply after reading the complete POST
        elif pid in ("p8", "p10"):
            self.reply({"result":"rejected"})
        elif pid == "p11":
            self.reply({"result":"revoked"})
        elif pid == "p12":
            self.reply(dict(id=pid, status="active", creator_id="owner", participant_id="guest"))
        elif pid == "p13":
            self.reply({"detail":"expired"},401)
        else:
            self.reply({"detail":"fixture"},503 if pid=="p5" else 409)


def execute(*args):
    subprocess.run(args, check=True, timeout=90, env=dict(PATH=os.environ["PATH"],HOME=str(Path.home())))


def portion(path, start, end=None):
    src = path.read_text()
    i = src.index(start)
    return src[i:src.index(end,i) if end else None]


def swift(tmp, origin):
    ui = IOS/"UI/Plans"
    network = IOS/"Data/Network"
    repo = IOS/"Data/Repository"
    queue = IOS/"Data/Service/PendingActionsRetryQueue.swift"
    execute(SWIFT,"-frontend","-parse",ui/"PlanDetailViewController.swift",network/"APIService.swift",
            repo/"BettingPlanRepository.swift",queue,IOS/"Data/Service/PendingActionsService.swift")
    assert "repository.postDoubleCheck" not in queue.read_text()
    controller = (ui/"PlanDetailViewController.swift").read_text()
    assert "waiting ? .exit : .decline" in controller and "plan.status == .active else" in controller
    assert "nav.viewControllers.first !== self" in controller and "presentDecisionIfReady()" in controller
    src = (HERE/"fixture.swift").read_text()
    src = src.replace("// models",portion(IOS/"Data/Model/Models.swift","struct BettingPlan:", "// MARK: - Badge Model"))
    src = src.replace("// identity",portion(repo/"AuthRepository.swift","struct OnlineAuthIdentity:", "struct OnlineAuthSessionChanged"))
    src = src.replace("// service",portion(network/"APIService.swift","    func decide(", "    func createResultShare("))
    src += portion(network/"APIService.swift", "private final class OfflineSingleAttemptDelegate")
    src += "\n"+portion(repo/"BettingPlanRepository.swift","class BettingPlanRepository", "    func createBettingPlan(")
    src += portion(repo/"BettingPlanRepository.swift","    func getBettingPlan(", "    func getUserBettingPlans(")
    src += portion(repo/"BettingPlanRepository.swift","    func decide(", "    func inviteParticipant(")+"}\n"
    (tmp/"main.swift").write_text(src)
    execute(SWIFT,"-swift-version","5","-sdk","/Library/Developer/CommandLineTools/SDKs/MacOSX.sdk",
            "-module-cache-path",tmp/"modules",tmp/"main.swift",network/"NetworkError.swift",
            ui/"PlanDetailViewModel.swift",queue,HERE/"QueueFixture.swift","-o",tmp/"swift-check")
    execute(tmp/"swift-check",origin)


def kotlin(tmp, origin):
    gradle = Path.home()/".gradle"
    lib = next((gradle/"wrapper/dists/gradle-8.2-bin").rglob("kotlin-compiler-embeddable-1.8.20.jar")).parent
    cache = gradle/"caches/modules-2/files-2.1"
    jars = ["retrofit-2.9.0", "converter-gson-2.9.0", "gson-2.10.1","okhttp-4.12.0",
            "okio-jvm-3.6.0","kotlinx-coroutines-core-jvm-1.7.3","javax.inject-1","annotations-13.0"]
    cp = ":".join(map(str,[next(cache.rglob(jar+".jar")) for jar in jars]+list(lib.glob("kotlin-stdlib-*.jar"))))
    remote, repo, ui = ANDROID/"data/remote", ANDROID/"data/repository", ANDROID/"ui/plan"
    activity = (ui/"PlanDetailActivity.kt").read_text()
    assert "if (isCreator) PlanDecision.CANCEL else PlanDecision.EXIT" in activity
    assert "askDecision(PlanDecision.ABANDON)" in activity and "viewModel.rejectPlan" not in activity
    standalone = (ui/"PlanListActivity.kt").read_text()
    assert "override fun onStart()" in standalone and "loadPlans(owner, currentStatus, forceRefresh = true)" in standalone
    for i,stub in enumerate((HERE/"stubs.txt").read_text().split("---\n")):
        if "// identity" in stub:
            stub = stub.replace("// identity",portion(remote/"TokenManager.kt","data class OnlineSessionIdentity"))
        (tmp/f"Stub{i}.kt").write_text(stub)
    files = list((ANDROID/"data/model").glob("*.kt"))+list(tmp.glob("*.kt"))
    files += [remote/(name+".kt") for name in ("ApiService","NetworkResult","RetryInterceptor","AuthInterceptor")]
    files += [repo/"BaseRepository.kt",repo/"BettingPlanRepository.kt",ui/"PlanDecision.kt",
              ui/"PlanDetailViewModel.kt",ui/"PlanListViewModel.kt"]
    execute("java","-Xmx384m","-XX:ActiveProcessorCount=2","-cp",str(lib)+"/*",
            "org.jetbrains.kotlin.cli.jvm.K2JVMCompiler","-nowarn","-no-stdlib","-no-reflect",
            "-classpath",cp,"-d",tmp/"out",*files,HERE/"Main.kt")
    execute("java","-Xmx96m","-cp",str(tmp/"out")+":"+cp,"MainKt",origin)


def main():
    with ThreadingHTTPServer(("127.0.0.1",0),Fixture) as server:
        Thread(target=server.serve_forever,daemon=True).start()
        for check in (swift,kotlin):
            calls.clear()
            reads.clear()
            with tempfile.TemporaryDirectory() as temp:
                check(Path(temp), f"http://127.0.0.1:{server.server_port}")
            expected = {(pid,"reject?expected_status=waiting_double_check"):1 for pid in ("p1","p5","p8","p9","p13","p14")}
            expected.update({("p2","cancel?expected_status=waiting_double_check"):1,("p4","abandon"):1})
            expected.update({("p10","reject?expected_status=pending"):1, ("p11","revoke"):1, ("p12","confirm"):1})
            assert calls == expected, calls
            assert reads == {"p1":1,"p2":1,"p5":1,"p9":1,"p14":1},reads
            print("PASS",check.__name__,"11 single writes, 5 readbacks, stale state/login and third account blocked",flush=True)
        server.shutdown()


if __name__ == "__main__":
    main()

# HTTP accept queue headroom

The live Courtside listener reached its 64-connection queue limit during ordinary desktop page loads. A bounded 30-second sample captured a full 64/64 queue and 18 additional host TCP listen overflows. Those pages request about 100 assets/modules. A separate six-load sample observed 21 listen overflows and multi-second document waits. The live timings include production workload and are observations, not a controlled latency benchmark.

Increase only `CourtsideHTTPServer.request_queue_size` to 256. This leaves bounded room for overlapping page bursts without changing provider concurrency, Lab workers, database behavior, eligibility, models, or scheduler policy. It does not promise that every source of server latency is resolved.

`test_http_burst` queues 96 local fixture connections while the accept loop is paused, then verifies every response body. It fails with the previous queue (connection timeout) and passes with 256 on Black-Box Python 3.14 and 3.12. Linux CI also runs it on both versions. The fixture uses no production data or credentials and changes no OS socket limit.

`http-burst-source-hashes.json` records this exact delta and its reversible projection. Earlier audit manifests and all 18 frozen authorities remain unchanged. Full local regression, private CI, backup/idle guards, an exact-file release, listener verification and ordinary live page checks remain release requirements. Raw operational evidence stays in ignored `reports/http-burst-headroom/` and `reports/lab-loading-reports/`.

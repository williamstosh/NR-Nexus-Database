# Private contribution intake / 私有社区贡献收件

[English](#english) · [简体中文](#简体中文) · [Dataset contract](datasets.md)

## English

One-click contribution sends already saved anonymous compatibility observations
and scene-reading candidates to a **private** inbox. A receipt means transport
was committed, not that a report was reviewed, accepted or published. The local
deployment candidate is not a live service yet. The transport schema is independent
of the public Scene Feed v1 catalog. The existing v1 Issue/export workflow remains.

The Worker only receives data and has no GitHub write permission. Owner operations
use the official D1 query API; players do not supply a token. Keep private exports
and the durable review ledger outside version control (for example a protected
private directory under the repository's ignored tmp folder, with a private backup).

### Local testing and owner review

The existing Python environment suffices. The local inbox uses the same
[SQL migration](../intake/migrations/0001_inbox.sql) as the Worker.
Example commands:

~~~sh
python -B -m unittest discover -s tests -p "test_intake_review.py"
python -B tests/intake_end_to_end.py node
python tools/intake_review.py --sqlite tmp/inbox.sqlite pull tmp/inbox-export
python tools/intake_review.py inspect tmp/inbox-export/<object_digest>.json --output tmp/inspection.json
~~~

For an authorized deployed inbox omit --sqlite and set CLOUDFLARE_ACCOUNT_ID,
CLOUDFLARE_DATABASE_ID and CLOUDFLARE_API_TOKEN securely in the maintainer's
environment. The D1 token needs read access for pull and write access only for
review-state updates. Do not commit credentials or put them in the client.
The CLI prints counts and review digests, not payloads or API credentials.

Pull uses keyset pagination, reads settled siblings when pending fragments exist,
checks committed batch receipts and record digests, reconstructs the original
ordered object and verifies its digest. Incomplete and conflicting objects never
enter automatic application. Inspect shows the supplied identity, actual consumer
observations, field comparisons, conflicting or withheld calibrations, and review
digest. Unknown games remain private until a maintainer verifies store/executable
identity and curates a game profile. Then inspect using --game-id <existing_game_id>.
Mapping does not restamp old observations or count them as new measurements.

Review intentionally separates three decisions. The review digest is the value
printed by inspect for the exact object and identity binding, not the HTTP receipt.

~~~sh
python tools/intake_review.py apply tmp/inbox-export/<object_digest>.json --ledger tmp/private-review --reviewed <review_digest> --reviewer maintainer --reason "Reviewed compatibility facts" --accept-report

python tools/intake_review.py apply tmp/inbox-export/<object_digest>.json --ledger tmp/private-review --reviewed <review_digest> --reviewer maintainer --reason "Reviewed this measurement" --field <rule_id>:motion --verify-calibration <event_digest>

python tools/intake_review.py --sqlite tmp/inbox.sqlite apply tmp/inbox-export/<object_digest>.json --ledger tmp/private-review --reviewed <review_digest> --reviewer maintainer --reason "Completed review; remaining candidates not accepted" --accept-report --complete
~~~

Repeat --field for the specific fields reviewed. Accepting a field adds a
learning candidate/evidence reference, **not** verified confidence.
Use --verify-calibration only for independently checked field events.
With --complete, records leave the pending queue; unselected fields remain
unaccepted. Use --reject for explicit rejection. Leave the review pending while
seeking more evidence. For a mapped report repeat the same --game-id at apply.

The tool replays against the latest catalog under the existing edit lock,
preserves the original report once, and allows later independently reviewed
fields from the same object. Each successful decision is recorded in the private
ledger before updating inbox status; interrupted marking may be retried.
The existing sources/field-reviews.json and sources/reviews.json retain their
distinct calibration and upstream-source review responsibilities.
Catalog changes still undergo the existing build, schema, transition, withdrawal,
Wiki and explicit release workflow. Receiving/reviewing never publishes directly.

### Capacity and retention

Pending submissions stay private until a maintainer completes or explicitly
rejects their review. There is no automatic expiry or deletion schedule at
launch. Only the project maintainer, using separately authorised private D1
administration, may approve a retention, archive or deletion operation.
Archive reviewed data first in a private backup; preserve the receipt,
record identity/digest and review ledger so retried submissions cannot become
new evidence. Neither the receiver nor the review CLI deletes inbox rows.

Review backlog, storage including indexes, actual request size and Cloudflare
usage govern capacity. As of December 2026 the Free limits are 500 MB per D1
database, 5 million read rows and 100,000 written rows per day, and 100,000
Worker requests per day with 10 ms CPU per invocation. See [D1 limits](https://developers.cloudflare.com/d1/platform/limits/),
[D1 pricing](https://developers.cloudflare.com/d1/platform/pricing/) and
[Worker limits](https://developers.cloudflare.com/workers/platform/limits/).
These are service limits, not promised application capacity. Monitor the D1
dashboard; if needed, pause the receiver without deleting D1. If capacity or
quota runs out, storage transactions fail, no successful receipt is emitted,
and clients retain pending batches and offline rules. Do not silently evict
pending evidence, increase the paid tier or split databases automatically.

Only anonymous technical facts are sent, not accounts, device identities, private
paths, raw logs, screenshots or textures. The network provider handles incoming
requests; the source address is not retained as contribution identity.
Problem feedback is a separate flow.

## 简体中文

一键贡献把本机已保存的匿名兼容观察和场景读取候选交给**私有待审核区**。
收件回执表示数据已经持久写入，不代表报告已审核、通过或发布。
目前为本地部署候选，服务尚未上线。运输格式独立于公开的 Scene Feed v1 数据格式；
原 v1 GitHub Issue/手工导出流程仍可使用。

接收端只写私有 D1，不持有 GitHub 写权限。维护者使用 D1 官方查询 API 拉取，
玩家不需要 Token。私有原包和审核档案保存于受保护的、被 Git 忽略的目录，
审核档案另有私有备份。不得作为公开构建产物。

### 维护者操作

使用现有 Python 环境，按英文段落命令执行真实 SQLite 本地测试及 pull/inspect。
SQLite 使用接收端同一份 SQL migration。
另获授权部署后，不传 --sqlite，由维护者环境安全提供 CLOUDFLARE_ACCOUNT_ID、
CLOUDFLARE_DATABASE_ID、CLOUDFLARE_API_TOKEN。拉取只需读权限，最终修改收件状态
才需写权限，凭据不得进入玩家端、源码或日志。

工具按记录 ID 分页、校验原始批次回执及各片摘要，聚合相同逻辑报告的分片，
保留原独立校准 ID 和完整摘要。缺片或损坏的对象不得进入审核应用。
检查结果显示真实消费者观察、字段对照、冲突、暂未映射的校准及审核摘要。
未映射游戏需人工核实商店/EXE 等线索、维护档案，再用 --game-id 指定已有游戏
重新 inspect，不重造校准或增加置信度。

审核分为报告接受（--accept-report）、候选字段接受（可重复 --field rule_id:field）
与独立核证（--verify-calibration）。具体命令见英文段落。仅接受候选不提升置信度；
校准须按实际证据单独核证。暂需补证保留待审状态；最终 --complete 结束本次复核，
未选项目不纳入；--reject 记录明确拒绝。报告始终保持原 ID，后续可独立核准其余字段，
并对最新公开基线重放。审核责任、时间、选择范围及对象保存在私有档案。
审核成功先写档案，再更新收件状态，失败可按原摘要重试。
原 sources/field-reviews.json 与 sources/reviews.json 分别记录真实校准及上游等价性
裁决，不互换。公开数据仍通过已有构建、格式、版本历史、撤回、Wiki 和明确授权发布流程。

### 容量与隐私

待审核原包私有保存至维护者完成审核或明确拒绝；上线初期不设自动过期或定时删除。
只有项目维护者通过单独授权的私有 D1 管理权限才能批准保留、归档、删除事项。
优先私有备份并归档已审数据，保留收件 ID、摘要、回执与审核档案，
旧重试不能成为新证据。接收器和审核 CLI 均不自动删除收件。

初期按实际审核积压、含索引的存储、请求大小及 Cloudflare 用量衡量容量。
2026 年 12 月免费版限单 D1 库 500 MB、每日读行 500 万、写行 10 万；
Worker 每日请求 10 万，单次 CPU 10 ms。以[D1 限额](https://developers.cloudflare.com/d1/platform/limits/)、
[D1 计费](https://developers.cloudflare.com/d1/platform/pricing/)和
[Worker 限额](https://developers.cloudflare.com/workers/platform/limits/)为准，
不把服务限额当作产品容量承诺。通过 D1 面板观察用量；必要时暂停接收，保留 D1。
实际存储或配额耗尽时事务失败，不返回成功回执；客户端保留待发批次与离线规则。
不静默删除待审证据，不自动升付费或分库。

贡献仅发送匿名必要技术事实，不包含账号、设备身份、私人路径、日志、截图和纹理。
网络服务商需要处理请求，但源地址不作为贡献身份保存。问题反馈是另一条独立流程。

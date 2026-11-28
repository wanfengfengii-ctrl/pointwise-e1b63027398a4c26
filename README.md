# 邻里助餐公益直播字幕台

编排员拿到主持人的定版讲稿后，导入具名字幕并保存修订。校样员选定修订，检查字幕能否在各自窗口内播完。值班员使用通过的校样开场。屏端操作员逐拍出画，值班员办理临时字幕并在失答时查单。交班员停止领新字幕后，以真实画面核对本班承诺，封存后凭册号复领。

## 运行

Python 3.11 标准库。控制台物化项目后，运行完整回归 `python3 -B check_project.py`。样例演示命令为 `python3 -B -m tests.test_open SampleShiftTests.test_sample_shift`，使用本机 HTTP 与独立临时库，数据来自 `fixtures/shift.json`。

手动运行时，在项目目录的两个终端启动以下服务。重复启动使用原库。初始化创建缺少的表和索引，样例稿通过业务接口显式导入。

```text
python3 -B -m screen.install --db screen.sqlite3 --port 8411
python3 -B -m issue.opening --db console.sqlite3 --port 8410 --screen-port 8411
```

## 公共请求

各接口均使用 JSON 对象和 HTTP POST。表中列出请求字段。成功和正常业务结局用 HTTP 200。错误响应含 `error` 和 `message`。

| 服务与路径 | 请求字段 | 返回 |
| --- | --- | --- |
| 控台 `/import` | `session_id`, `cues` | `session_id`, `revision_id` |
| 控台 `/draft` | `session_id`, `revision_id` | 原修订和字幕 |
| 控台 `/proof` | `session_id`, `revision_id` | 固定 `proof_id`、修订、字幕、`placements` 和 `beats` |
| 控台 `/open` | `proof_id`, `request_id` | `program_id`, `release_id`, `status` 为 `opened` 或 `pending` |
| 控台 `/release` | `release_id` | 发行号和所用的完整 `proof` |
| 控台 `/insert` | `program_id`, `request_id`, `text`, `duration`, `first`, `last` | 原申请结局 |
| 控台 `/status` | `program_id`, `request_id` | 原申请结局 |
| 屏端 `/tick` | `program_id`, `beat` | 本拍的实显记录 |
| 屏端 `/view` | `program_id` | `program_id`, `release_id`, `through`, 按拍排序的 `frames` |
| 控台 `/seal` | `program_id`, `request_id` | `incomplete` 及原因，或 `sealed` 及 `book` |
| 控台 `/book` | `book_id` | 和封存相同的 `sealed` 应答 |

草稿字幕是 `cue_id`, `text`, `duration`, `first`, `last`。标识使用非空字符串，正文为非空字符串并原样保存。第一拍为 1，节目末拍为 10000。`first` 和 `last` 均含在允许起显的窗口内，长度为 `duration` 的字幕须在节目拍域内连续显示。拍数均为整数。校样 `placements` 存字幕标识和起拍，`beats` 逐拍列出占用的表位及字幕标识。校样按字幕标识排序，在所有完整方案中取起拍向量最小者。空稿使用空排程。导入重号、非法字段或逆序窗口返回 422 `invalid_input`，无合法完整排程返回 422 `no_schedule`。未知场次、记录或节目返回 404 `not_found`。

开场请求号在控台内唯一。同号同参可继续装载或复领原节目，换校样复用号返回 409 `request_conflict`。现场申请号在同一节目内唯一，同号同参可续办或复领，异参返回 409。申请 `status` 为 `pending`、`incompatible` 或 `accepted`。只有 `accepted` 带 `receipt`，首执保存原节目、申请、现场裁决时的已显拍和计划版本。首执的版本是历史裁决出处。可移动字幕仍受自身原窗口约束。

屏端从第 0 拍开始，`tick` 仅接受下一拍，跳拍或重复拍返回 409 `unexpected_beat`。查询 `/view` 可查实失答的拍。`frames` 每项有 `beat`, `key`, `text`, `origin`。空拍的后三项为 `null`。发行来源携带发行、修订及字幕身份，临时来源携带原申请身份。已起显的字幕占完剩余连续拍。

节目完成实显后再调用 `/seal`。服务逐项核对实际起拍、连续时长、正文和来源。仍待查、屏端不可达或显示未齐时可用原号复办。封存后同节目返回原册，保留首次封存请求号，新的插入返回 409 `sealed`。册页按实际起显拍排序，空拍无需册页，空节目可以封存空册。

## 本机服务间请求

同一可信本机的控台向屏端 `/install` 发送 `program_id`, `release`。同一装载反复投递保留进度。`/change` 接收 `program_id`, `request_id`, `cue`，其中字幕身份等于申请号。结果包含 `decision`。`/outcome` 接收 `program_id`, `request_id`，在结果尚无记录时返回空决定。现场提交后的决定可按原号查回。

操作员用 `/plan` 的 `program_id` 读取当前完整表及 `version`。`/publish-plan` 接收 `program_id`, `version`, `placements`，以屏端原身份键投递同一版计划。可交付当前义务的合法放置，须原样保留已经起显的放置。变更后的计划有新版本，低于当前版本的投递返回 `stale`，当前表保持。版本匹配但放置不满足现有义务时返回 409 `plan_conflict` 或 422 `invalid_timeline`。

---
code:
  - skills/dev-task/**
  - tests/test_worktree.py
---

# 开发任务

## 用途

给所有仓库提供同一套任务流程：小修改以外的开发任务先讨论并写任务记录，再由用户选在哪做：在主检出直接改 `main`，或者在仓库旁常驻的 worktree 槽位里做、经受控检查合入 `main`；主检出干净时建议主检出，否则建议槽位。小修改直接在主检出改 `main`，不写记录。它作为全局 skill `dev-task` 由 `sync.py` 部署到三个工具，被操作的仓库只需在 `.gitignore` 里忽略 `/scratch/`。

可观测结果：

- 主检出旁出现 `<主检出目录名>.worktrees/`，内含编号槽位 `1/`、`2/`……
- `git log --first-parent main` 上每个任务一个合并提交 `merge(<scope>): ...`，正文是验收结果和未验证项，带 `Merge-Check:` trailer，发生过冲突时带 `Conflicts:`，描述了被改代码却没改的文档各带一条 `Docs-Unchanged:` 写明理由。
- 任务中途要另一个版本（如 A/B 比较的基线）时借用槽位，仓库里不再散落别处的 worktree；为借用新增的临时槽位在任务合入或归还时消失。
- 分支改了某篇文档 `code:` 所列的代码却没改这篇文档时，合入在动任何东西之前就拒绝。
- 任务所在工作树（主检出或槽位）的 `scratch/tasks/<任务名>/` 存放任务记录和其他过程文件，由 agent 手动删除。

操作步骤、合入流程、暂停条件、配置项和限制以随 skill 部署的 [SKILL.md](../../skills/dev-task/SKILL.md) 与 [reference.md](../../skills/dev-task/reference.md) 为准，行为规则只在那里写全。本文写维护时才需要的：设计理由、每条不变式由哪个测试守护、只有改引擎时才要知道的约束。

## 入口与关键符号

- `skills/dev-task/scripts/worktree.py`：CLI 子命令 `status`、`add`、`take`、`borrow`、`release`、`merge`（`--continue`、`--abort`）。先找这些符号：`load_repo`、`load_project_checks`、`Check`、`Die`、`Paused`、`is_idle`、`scratch_ignored`、`acquire_lock`、`merge_lock_stale`、`process_alive`、`select_checks`、`check_environment`、`merge_finish`、`check_docs`、`described_code`、`changelog_misplaced`、`fetch_submodule_commits`、`Borrow`、`blockers`、`unsaved`、`release_slot`、`remove_slot`。
- `skills/dev-task/assets/TASK.md`：任务记录模板。

## 流程

```mermaid
flowchart TD
    discuss["讨论任务时检查验收盲区，对照领域实践查漏，比较可选方案"] --> place{"用户选在哪做：主检出干净时建议主检出，否则建议槽位"}
    place -->|主检出| confirm
    place -->|槽位| take["take 任务名：取空闲槽位，不够且未到上限时 add；从 main 拉同名分支，确认 scratch/ 被忽略"]
    take --> confirm["确认范围时一并推荐是否审查并说明理由，用户决定后记入 task.md，已有决定不重复问"]
    confirm -->|主检出| mainwork["在主检出开发；用户要求时才提交到 main"]
    confirm -->|槽位| work["在槽位里开发；用户要求时才提交到任务分支"]
    work --> verify["验证交付结果，回写长期有用的信息"]
    mainwork --> verify
    verify --> reviewed{"task.md 中用户的最新审查决定"}
    reviewed -->|审查且客户端支持| review["审查自基准提交以来的全部改动，逐条核实。真问题修并复验，范围外记进 docs/todo/，误报留证据"]
    reviewed -->|不审查或客户端不支持| report
    review --> report["报告验收结果、行为变化、文档、与约定的偏差和未验证项。用户要求审查时补充审查结果和发现的处置"]
    report -->|主检出任务| giveback["比较结束或取消时归还借用，不等待提交"]
    report -->|槽位任务| merge["用户说合入：先提交还没提交的改动，再 merge -m 'merge(scope): ...'"]
    merge --> pre["校验标题与 scope、文档门禁、主检出干净、各检查的 check_env"]
    pre -->|描述了被改代码的文档没改，也没写理由| work
    pre --> start["取合入锁，建合入状态目录，槽位切到 main，git merge --no-ff --no-commit"]
    start -->|冲突| pause["退出码 3，合入锁留给本槽位"]
    start -->|无冲突| changelog["做 CHANGELOG 错位检查，从合并结果里重读仓库的检查"]
    pause -->|解决并 git add 后 merge --continue| pre2["校验 main 未动与各检查的 check_env"]
    pre2 --> changelog
    pause -->|merge --abort| back["槽位回到任务分支，放锁"]
    changelog -->|错位| pause
    changelog --> check["提交合并，按序执行合入检查"]
    check -->|失败或工作树变脏| back
    check -->|通过| ff["主检出的 main 快进到合并提交，删任务分支，槽位空闲，归还任务借用的槽位"]
```

所有命令在调用进程内同步执行。Git 公共目录中的 `worktree-take.lock` 串行化槽位分配、借用和归还，`worktree-merge.lock` 串行化合入。归还持有分配锁期间才读取归属、检查未保存工作、切换或注销槽位，避免等待锁时槽位已被其他任务重借。`test_release_reads_ownership_after_locking`

## 不变式与边界情况

只在本文写全的规则：

- 仓库按当前目录定位，不按脚本位置：引擎部署在工具目录里，不在任何仓库里。`test_runs_from_a_subdirectory_of_the_main_checkout`
- 引擎内部用完整引用或提交 SHA。CLI 接受的短分支名先解析到本地分支，保留相对版本后缀，避免被同名标签遮蔽。`test_a_tag_named_like_the_branch_or_main_is_ignored`、`test_borrow_uses_the_branch_when_a_tag_has_its_name`
- 合入状态记下任务分支的提交：`--continue` 核对正在进行的是这个提交并入记录的 `main`，提交合并后核对两个父提交。`test_continue_refuses_a_different_merge`
- 仓库配置读源码直接编译，不走 import：import 会在被操作仓库的 `tools/` 下写 `__pycache__`（没被忽略时合入停在未跟踪文件上），还可能读到旧缓存。测试按 SKILL.md 的方式调用、不加 `-B`。`test_loading_the_config_leaves_no_bytecode`
- 主检出快进时不覆盖被忽略的文件（git 默认会覆盖）。`test_merge_keeps_ignored_files_of_the_main_checkout`
- 失败后回不到任务分支时，合入锁和状态目录都留着，清理后用 `--abort` 收尾。`test_check_that_blocks_the_way_back_keeps_the_merge_for_abort`
- `take` 在槽位切到 `main` 之后确认 `scratch/` 被忽略，否则撤掉新分支并拒绝：未忽略时任务记录是未跟踪文件，槽位不再空闲，合入也会停在未跟踪文件上；主检出里未提交的 `.gitignore` 管不到槽位。`test_take_needs_scratch_ignored_on_main`、`test_task_records_leave_a_slot_idle`
- 引擎不写任务记录，也不读取内容。主检出任务没有分支，用 `scratch/tasks/<任务名>/` 的目录身份区分同名记录。合入后任务记录仍在原槽位里。`test_merge_keeps_the_task_record`、`test_record_replacement_does_not_inherit_the_previous_task`
- `take` 生成任务标识，主检出没有任务记录时用首次借用生成的标识。每次借用另有独立编号。槽位 Git 目录内的 `worktree-borrow.owner` 和 `worktree-borrow.json` 分别原子写入。读取时核对归属、借用编号、临时属性和目录身份。两份记录只剩一份时暂停复用，避免误删或重复借出。`test_a_borrowed_slot_is_not_handed_out_again`、`test_a_later_task_cannot_inherit_leftover_borrows`、`test_truncated_or_invalid_markers_never_authorize_removal`、`test_missing_borrow_marker_does_not_free_the_slot`
- `blockers` 检查当前索引、目标树和已初始化子模块的目标提交。`borrow` 和 `take` 跳过不安全的槽位，合入前切到 `main` 或归还时遇到阻挡会保留现场。Windows 下删除链接只处理链接本身。`test_take_skips_a_link_over_a_tracked_folder`、`test_merge_refuses_a_junction_before_switching_to_main`、`test_submodule_checkout_cannot_overwrite_ignored_files_or_link_targets`、`test_deleting_a_slot_leaves_the_targets_of_its_links_alone`、`test_a_link_replacing_a_tracked_folder_is_not_written_through`
- 旧基线和主检出的忽略规则可能不同，借用时逐文件记录原有未跟踪路径。归还按新文件识别补丁，旧缓存即使变成未跟踪文件也不会被整目录删除。递归检查子模块改动，临时槽位还要检查子模块本地分支。`test_new_file_under_a_preexisting_directory_is_unsaved`、`test_files_only_newer_versions_ignore_are_not_unsaved_work`、`test_submodule_ignore_cannot_hide_local_work`、`test_nested_submodule_local_work_survives_release`
- 进 `main` 的就是合入检查验证过的合并提交：`--continue` 时 `main` 已移动则拒绝（`test_continue_refuses_when_main_moved`）；检查运行期间 `main` 被并发移动 `unguarded`。
- `--continue` 在提交合并前重跑各检查的 `check_env`，不满足时停下，已解决的冲突留在槽位里。`test_continue_checks_the_environment_before_committing`
- 文档门禁只比较分支自己的改动（`main...<任务分支>`），所以能在拿锁前判断，`main` 之后怎么动都不影响结论；拒绝时什么都没动。`test_unchanged_docs_of_changed_code_refuse_the_merge`、`test_docs_of_other_code_do_not_matter`
- `--docs-unchanged` 只能用在门禁确实列出的文档上，免得合并提交里留下没有根据的理由。`test_reason_must_name_a_doc_the_merge_lists`
- `code:` 写成引擎读不出的列表（如 `[a, b]`）时报错，不当作没有：否则门禁悄悄失效。`code:` 后面直接跟一个值的是别的系统的字段，忽略。`test_code_list_the_merge_cannot_read_is_an_error`
- Windows 上锁文件交接时可能暂时拒绝创建、读取或删除，短暂重试后仍失败则报错。`test_permission_error_during_lock_handover_is_retried`
- 判断锁持有进程是否存活时不向它发信号（Windows 上 `os.kill(pid, 0)` 会发 CTRL_C_EVENT）。`test_process_alive_does_not_signal_the_process`

以下规则写在 [reference.md](../../skills/dev-task/reference.md) 或 [SKILL.md](../../skills/dev-task/SKILL.md)（括号里是小节），这里只列守护测试：

- 没有本地 `main` 时任何命令都拒绝（Limits）：`test_refuses_a_repo_without_main`
- 分支名校验（SKILL Start）：`test_take_validates_the_branch_name`
- 槽位上限与 `add --force`（SKILL Start）：`test_take_refuses_when_slots_are_full`、`test_add_respects_the_limit_unless_forced`
- 空闲槽位的定义，`take` 只复用空闲槽位（Slot states）：`test_take_skips_busy_slots`、`test_take_reuses_an_idle_slot`
- 借用优先复用空闲槽位，归还后保留构建文件；没有空闲的就新增临时槽位，不占上限，归还时删除（Borrowed slots）：`test_borrow_reuses_an_idle_slot_and_release_keeps_its_build_files`、`test_without_an_idle_slot_a_temporary_one_is_added_past_the_limit`、`test_temporary_slots_leave_the_limit_to_the_others`
- 合入成功后归还，归还不了不影响合入（Borrowed slots）：`test_corrupt_unrelated_marker_is_only_a_warning_after_merge`、`test_merge_releases_what_the_task_borrowed`、`test_unsaved_work_in_a_borrowed_slot_does_not_fail_the_merge`
- 有没保存的工作时不归还，除非 `--discard`（Borrowed slots）：`test_release_keeps_unsaved_work_unless_discarded`、`test_unsaved_work_in_a_submodule_counts`、`test_work_on_a_branch_is_not_unsaved`
- 被占用的临时槽位原样保留、可以再还（Borrowed slots）：`test_a_slot_in_use_is_left_whole_and_can_be_released_later`；没删完的下次 `release` 接着删：`test_release_finishes_an_interrupted_removal`
- 任务已不在的借用由 `status` 标出（Borrowed slots）：`test_status_points_out_a_borrow_whose_task_is_gone`
- 合入前主检出在 `main` 上且干净（Merge 第 1 步）：`test_merge_needs_a_clean_main_checkout_on_main`
- `check_env` 不满足时不拿锁、不切离分支（Merge 第 1 步）：`test_project_check_env_fails_before_taking_lock`
- 仓库配置加载失败或 `select_project_checks` 不可调用时在拿锁前报错（Repo checks）：`test_invalid_config_fails_fast`
- 移动或删除被描述的代码也触发文档门禁（Doc gate）：`test_moving_described_code_away_needs_its_doc_too`
- 不改文档的理由经过暂停仍写进合并提交（Merge 第 4 步）：`test_reason_for_an_unchanged_doc_survives_a_pause_into_the_commit`
- 暂停条件：冲突未解、未暂存或未跟踪文件、CHANGELOG 行错位（Merge 第 3 步）：`test_continue_refuses_unresolved_files`、`test_continue_pauses_on_untracked_files`、`test_changelog_lines_stay_unreleased`、`test_changelog_lines_moved_by_a_release_pause_the_merge`、`test_changelogs_in_subdirectories_are_checked_too`
- 暂停后合入锁仍归该槽位（Merge 第 3 步）：`test_paused_merge_keeps_its_lock`
- `main` 只在最后一步快进，提交合并或检查失败时不动（Merge 第 5 步）：`test_failed_check_leaves_main_unchanged`
- 改名按删除加新增计，挪出受检路径也触发检查（Merge checks）：`test_moving_a_file_out_of_a_checked_path_still_triggers_project_check`
- 子模块（Limits）：新槽位初始化由 `test_add_initializes_submodules` 守护；推进 `main` 前把只在槽位里的子模块提交取到主检出，单层由 `test_unpushed_submodule_commit_reaches_the_main_checkout` 守护，嵌套子模块 `unguarded`；`take` 复用、合并、回退之后的同步 `unguarded`。

## 决策

本仓库没有 `docs/adr/`，塑造本特性的取舍记在这里：

- **引擎随 skill 部署**：`sync.py` 把 skill 目录原样复制到三个工具，每份自带引擎和任务模板，互不依赖，任何仓库不拷脚本就能用。团队成员都从本仓库部署它，被操作的仓库里不放引擎副本。
- **skill 叫 dev-task，引擎仍叫 `worktree.py`**：skill 管整个任务流程，用不用 worktree 是它在开工时才定的，主检出干净时默认不用，所以名字不带 worktree；引擎和各仓库的 `tools/worktree_config.py` 只管槽位和合入，名字说的正是 worktree。
- **开始与收尾合成一个 skill**：两者共用引擎和任务记录规则，分开只会多一条常驻的 description。
- **仓库只能定制合入检查**：引擎不知道各语言怎么构建和测试，`select_project_checks` 是唯一扩展点；槽位上限、标题与 scope 规则、CHANGELOG 规则对所有仓库一样，免得每个仓库各写一套。分支改动的每个 `CHANGELOG.md` 都查，多应用仓库各应用的 CHANGELOG 不必另外配置。文件仍叫 `tools/worktree_config.py`，旧模板模型的仓库里已有同名文件；那里的其他配置项引擎不再读取，也不报错，ai-project-setup 适配时删掉它们。
- **开发任务放在哪由用户每次选，主检出干净时建议主检出，否则建议槽位；讨论定下做什么之后再定**：不需要并行时，主检出省掉 take、merge，也省掉 Claude Code 每次进槽位都要弹的确认；主检出里已经有别的改动时，放进槽位就不会混在一起。「干净」只看 git，即在 `main` 上且 `git status --porcelain` 为空，由 agent 按 SKILL.md 判断，不进引擎（2026-12-21 用户拍板）。这个口径认不出另一个已经在主检出开工、但还没改文件或只做了提交的会话，所以只作为建议，由用户来选。在主检出做的代价是：没有合入检查和文档门禁；有未提交的已跟踪改动时，所有槽位的合入都会被拒绝（`main_checkout_ready`）。小修改不值得一次 take 和 merge，始终留在主检出。是不是小修改，要先知道规模和影响面才能判断，所以位置放到讨论之后再定。
- **小修改的边界写在全局提示词里，本 skill 只引用**：agent 自认是小修改时不会加载本 skill，写在这里它读不到边界。边界看影响面而不只看规模：一行就能改掉协议字段。
- **在讨论范围时检查验收标准能否证明目标达成**。例如，优化批量导入时只验耗时，漏掉一半记录的实现也可能通过。及早提出这类遗漏和可复用的现成方案，用户就能在投入开发前权衡取舍，无需多一轮确认。
- **写代码前由用户确认目标、验收标准和限制**。方向由用户定，实现由 agent 定。只在事后审 diff 时，方向早已被 agent 定下。引擎不检查 task.md 的 `用户确认`：它由 agent 自己写，检查防不住误标，还要让引擎去读任务记录。
- **范围由交付目标、验收标准和用户明确提出或认可的限制界定**。开工时往往还不知道根因和会改到哪些文件。预列允许改动的文件会把猜测变成约束，换一条可行路线也要等用户批准。把确认留给真正改变约定的事，agent 就能依据新证据推翻原先的假设，同时避免自行扩大交付范围。
- **开工时由用户决定是否做收尾审查**。审查会额外占用时间和算力。确认范围时已经能评估出错的影响和验证可能漏掉的问题，agent 可以据此给出建议，用户也能在同一轮权衡成本和收益。用户选择跳过时也要记下，避免换会话后被误认为尚未决定。
- **Claude Code 显式传入审查级别**。code-review skill 省略级别时会沿用用户上次手敲的级别。级别由用户指定，没指定就用 `high`。`max` 会开很多子 agent，成本最高，不由 agent 自行选用。只有用户能发起 `ultra`，可选级别止于 `max`。
- **审查范围由 agent 显式给出**：Claude Code 的 code-review 不带目标时以 `origin/HEAD` 为起点，会把本地 `main` 还没推送的提交一起审；槽位任务合入本地 `main` 后常常没马上推送，下一个任务的审查就会重审它们。所以传目标 `<基准提交>...HEAD`。按 git 语义三点范围不含工作区，但这个 skill 会一并审已跟踪文件的未提交改动；未跟踪文件只有 `git add -N` 之后才审得到，而不带目标时不用。实测（2026-12-18，Claude Code 2.1.352，临时仓库，`low` 级别，各一次）：不带目标时，未推送的无关提交、未提交改动、未跟踪文件全部报出；范围目标排除了未推送的提交，报出了已提交和未提交的改动以及 `git add -N` 过的新文件，漏了没 `git add -N` 的未跟踪文件。审查后要把 `git add -N` 撤掉：intent-to-add 条目在 `git status --untracked-files=no` 里算已跟踪文件的改动，留在主检出会让 `main_checkout_ready` 拒绝所有槽位的合入，`git stash` 遇到它也会失败。基准提交在用户确认时记下 `HEAD`：主检出任务中途提交过之后，就推不出起点了。
- **审查放在回写之后**：回写的文档也是改动，一起审；审查引出的修复再重做受影响的回写。
- **审查发现由 agent 逐条核实后处理，不用 `--fix`，只审一轮**：审查会报误报，不核实就改会引入无谓改动。核实者就是写代码的 agent，容易替自己开脱，所以判为误报的在报告里附证据，供用户复查。只审一轮，免得审、修、再审没完没了；修复本身没再审过，用户从报告里能看到改了什么。
- **各客户端用自带的审查，Antigravity 跳过**：Claude Code 的 code-review skill 和 Codex 的系统 skill `review-agent`（本机 codex-cli 0.179 自带；显式写 `$review-agent`，交给子 agent 跑；不用非交互的 `codex review`，因为随 VS Code 扩展安装的 codex 不在 PATH 上）都能由 agent 发起；Antigravity 只有用户用的 Review 面板和 CLI `/diff`，内置 skill 里也没有审查类的（2026-12-18 查阅 [官方文档](https://antigravity.google/docs/review-changes?tab=cli) 与本机安装）。用户要求审查时，Antigravity 跳过这一步，并在报告中说明未能审查的原因。
- **task.md 只保留当前约定和接手、验证、回写所需的信息**。长讨论中断后，接手者需要分清哪些是用户的要求、哪些还只是假设。逐步追加进度、失败尝试和旧方案会让过时判断继续影响后续工作。要回写的决策和踩过的坑仍须当场记下，否则上下文压缩或换会话后，收尾时就没有回写的依据。必要的证据可以链接到同目录的日志，另写一份规格或计划则容易与当前约定分叉。
- **任务记录放各工作树自己的 `scratch/tasks/<任务名>/`**：`scratch/` 是全局规则给所有过程文件定的位置，记录就在会话的工作区里；除了开工时随任务移进槽位那一次，不需要符号链接（Windows 要开发者模式）也不需要沙箱额外授权写主检出。按任务名分目录，槽位复用时上个任务没删的记录不会混进来；删除留给 agent，因为只有它知道内容是否已回写。
- **`/scratch/` 由仓库的 `.gitignore` 忽略**：引擎只检查、不代写 `info/exclude`，忽略规则随仓库走，对团队可见，每个 clone 都一样。
- **槽位在仓库旁、常驻并按编号复用**：放在主检出之外，槽位里缺东西时会直接报错；放在主检出里面（包括 `.claude/worktrees/`），很多工具会沿上级目录找到主检出，悄悄用错东西。2026-12-23 在 Windows 上实测放在里面的后果：槽位还没有 `build/` 时，clangd 套用主检出的 `compile_commands.json`；Node 解析到只装在主检出的包；槽位的 `.git` 文件丢失后，git 命令落到主检出的 `main`；主检出的 `git clean -ffdx` 连未提交的改动一起删掉槽位（只有一个 `-f` 时会跳过）；不看 `.gitignore` 的递归搜索每个文件出现两份。会话启动时加载哪份 `AGENTS.md` 不是理由：Claude Code 2.1.355 和 codex-cli 0.180 在两种位置都只加载槽位自己的。代价是进入槽位要多确认一次，见 [reference.md](../../skills/dev-task/reference.md)。常驻并复用，各语言的构建和依赖缓存才能跨任务保留。
- **A/B 比较借用槽位，不另建 worktree**：散落各处的 worktree 没人清理，放在仓库里面的还有上一条说的问题。优先复用空闲槽位能省一次检出和子模块克隆。为借用新增的槽位随任务删除，所以不询问、不占上限（2026-12-23 用户拍板）；上限防的是长期占着磁盘的槽位。
- **归还时遇到没保存的工作就保留并报告**（2026-12-23 用户拍板）：基线上试的补丁删了找不回来；多留一个槽位的代价小，`status` 也一直看得到它。
- **临时槽位先登记再改名**。Windows 下改名能先发现占用，Git 注销登记时也不会穿过 Junction 清空链接目标。删除凭据在 Git 公共目录中，独立于即将删除的工作树。重试只处理本任务凭据指向、且目录身份仍匹配的路径。注销失败且 Git 登记仍在时恢复原路径。`test_release_does_not_trust_a_removal_prefix`、`test_locked_slot_is_not_renamed_and_can_be_released_after_unlock`、`test_failed_unregister_restores_the_checkout_and_registration`、`test_replaced_pending_directory_is_never_deleted`
- **文档门禁在拿锁前拒绝，而不是像 CHANGELOG 错位那样暂停**：补文档是任务分支上的普通提交；暂停会一直占着合入锁，其他槽位都要等。
- **文档不改也能过，但要写理由**：强制改文档会让纯重构催生无意义的修改；理由留在合并提交里，事后能查。
- **路径匹配交给 git 的 `:(glob)`**：支持的最低 Python 3.10 没有处理 `**` 的标准库匹配，自己写容易与 git 的规则不一致。
- **合入用 `--no-ff`，`main` 只快进**：保留分支上的真实提交，便于审查和整组回退；先在槽位里验证合并结果再推进 `main`，主检出不会停在半合并状态。
- **agent 不自行提交，任务分支上也一样；skill 不复述这条**：提交时机以全局指令为准，用户明确要求才提交；skill 只写提交放在哪个分支，以及「合入」本身就是要求、合并前先提交还没提交的改动。任务分支上的提交合入前还能改，但用户要先看过改动再决定提交。
- **发版只在 `main` 上做，任务记录不提交**：并行分支不会撞版本号，仓库历史里也不堆进度噪声。
- **引擎只用 Python 标准库**：各平台行为一致，部署后不需要装依赖。

# T3 Code 直接发布说明（A股盘后复盘 → GitHub Pages）

本仓库已由 **T3 Code** 接管作为主发布源，公开站点地址：
- https://chenchen1228.github.io/a-share-review-archive/

原 `chatgpt.site` 每 15 分钟自动拉取镜像已停用，改为推送 `docs/` 到 `main` 分支后由 GitHub Actions 自动校验并部署到 GitHub Pages。

## 每日复盘执行流程（工作日 18:30 Asia/Shanghai）

1. 先核对当日是否为 A 股真实交易日（休市日/节假日跳过，不伪造收盘数据）。
2. 遵循本机 skill 规范 `/Users/chen/.codex/skills/a-share-post-close-review/SKILL.md` 及参考文档取数并分析：
   - 指数与成交额/涨跌家数（上证、深成指、创业板、科创50、科创100、中证1000、沪深300、上证50）
   - 细分行业与细分概念资金（东方财富口径，包含机器人→人形机器人/减速器/执行器/机器视觉、芯片、光通信与算力、AI应用、航天卫星等最近 3 个交易日资金，注明“概念间可重叠，不可加总”）
   - 两融余额及融资净买入（严格披露 T+1 滞后，不跨日拼接）
   - A50 股指期货与外围市场（如美债收益率）
   - 狼大历史知识库检索：
     `/Users/chen/.codex/skills/a-share-post-close-review/.venv/bin/python /Users/chen/.codex/skills/a-share-post-close-review/scripts/query_wolf_knowledge.py <关键词...> --split-keywords --limit 10`
   - 公开页面严禁包含历史言论正文和账户敏感凭据（仅保留 post_id、posted_at、source_sheet、content_sha256、label、application）。
3. 参照 `docs/snapshot.json` 中最近一期（例如 `2026-12-04`）的结构组装当日 JSON 数据包，包含 6 张查询表：
   - `reports`（1 条：含 `review_date`, `title`, `summary`, `confidence`, `observed_at`, `next_date`, `markdown`, `focus_industries`, `continuity_note`, `invalidation`, `scenarios`, `visuals`, `markdown_sha256`）
   - `industry_flows`（细分行业与概念三日资金）
   - `indices`（8 大指数收盘与涨跌幅）
   - `market_summary`（全市场成交额、涨跌家数、涨停/跌停、两融等）
   - `wolf_evidence`（狼大历史框架映射，不含原文正文）
   - `indicator_table`（固定 14 行多空指标表，编号 1–14）
4. 先同步远端 `git pull --rebase origin main`，再运行合并与发布：
   ```bash
   python3 publish_daily_review.py --packet /tmp/daily-review-YYYY-MM-DD.json --push
   ```
5. 推送后确认 GitHub Actions `Deploy A-share review to GitHub Pages` 部署成功，并核验公开页面最新日期已更新。

## Codex 历史会话归档
- `/Users/chen/Documents/Codex/t3-migrated/history-archives/02-a-share-review-history.md`

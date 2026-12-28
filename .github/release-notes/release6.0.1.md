## 中文

- **一键配置数据层**。批量设置所有 DATA 层或单独更新当前层，支持材质覆盖、AOV、集合可见性、通道优化和采样数。旧工程未标记的数据层默认锁定，配置与 Cook 独立执行。
- **一键清理灯光组**。逐层检查，预览后只移除无用列表项，保留物体和世界环境的分组。修复几何节点实例漏检和预览页码越界。
- **重构合成节点管理**。修复长名称导致的连线失败，改善重复 Cook 时的节点复用和手动设置保留。

## English

- **One-click DATA Layer setup** for all layers or the active pair. Configure material overrides, AOVs, collection visibility, passes and samples independently of Cook. Unmarked legacy DATA layers start locked.
- **Light Group cleanup** checks each layer separately. Preview removals without changing object or world assignments. Fixed Geometry Nodes instance detection and preview pagination.
- **Improved node management** fixes wiring failures with long names and preserves denoiser settings when reusing nodes.

[完整更新说明 / Full release notes](https://github.com/RolandVyens/Industrial-AOV-Connector/releases/tag/release6.0.1)

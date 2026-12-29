![IAC](https://github.com/RolandVyens/Industrial-AOV-Connector/assets/30930721/95a2f623-6158-438b-aaa7-34e6ac099c47)

# Industrial-AOV-Connector / 工业化AOV输出器
### 简洁而强大的AOV输出工具，为专业合成而生。

### Simple But Powerful AOV Output Tool, born for professional compositing.
======================

Support me on [superhive](https://superhivemarket.com/products/industrial-aov-connector) [爱发电](https://www.ifdian.net/a/mogubobi2)

Install on [blender extensions](https://extensions.blender.org/add-ons/industrial-aov-connector/)

Co-work with [Industrial Light AOV Splitter](https://github.com/RolandVyens/Industrial-Light-AOV-Splitter) and nuke script

======================

### [**`Documentation`**](https://cgweave.com/en/industrial-aov-connector/manual/) [**`文档`**](https://cgweave.com/zh/industrial-aov-connector/manual/) [**`Documentation française`**](https://cgweave.com/fr/industrial-aov-connector/manual/)

[Repository manual / 仓库手册](manual/00_catalogue.md)

**插件面板位置：属性面板→视图层**

**Plugin panel location: Properties Panel→View Layer**

======================

![3 0界面](https://github.com/user-attachments/assets/a35ebfd8-acd5-495b-b23a-33b4fe298d75)

插件版本 / Add-on version: **6.0.2** · Blender **4.2+**

**自动关闭默认渲染输出：** 在插件偏好设置 → 核心功能中配置，默认开启。创建或更新节点树后自动关闭场景 `Save Output`，通过 File Output 节点保存 AOV。此功能需要 Blender 5.2 或支持该功能的版本。

**Automatically Disable Default Render Output:** Enabled by default under add-on Preferences → Core Function. Creating or updating the node tree disables scene `Save Output`, letting File Output nodes save AOVs. Requires Blender 5.2 or a build that supports this feature.

**现在自定义路径tag功能需要修改格式，目前跟blender官方变量相同，兼容性有问题不能用。**

**The current custom path tag feature needs to be modified due to format compatibility issues with Blender's official variables, which are causing functionality problems.**

支持材质通道分层与灯光组分层，也支持混合分层。从设计之初就支持多个视图层。本插件可以智能地帮你连接渲染aov与图层，智能地根据输出类型使用降噪节点，将三维数据层（position/normal）转换为nuke标准（fusion和ae理论上也可以直接用）。2.1以后还支持高精度无锯齿z和p层，以及假deep通道。

Supports material based aovs and light group based aovs, also can do hybrid. Supports multiple Viewlayers from scratch. This plugin can make output nodes automatically for you, intelligently make denoise nodes based on the outputs' type, convert position/normal pass to nuke standard passes (fusion and ae can also use in theory). After version 2.1, the plugin can output hi-res anti-aliased z and p channel, and a fake deep channel.

Join [Discord](https://discord.com/invite/qGyYXUNTnm) for discussion

---
**Update Log:**

2026.12.29: version 6.0.2

- 创建或更新 DATA 层时自动关闭体积并覆盖空白世界。修复源层世界覆盖丢失，跳过带动画的预设。取消锁定，Setup All 会更新匹配的旧层。
- DATA layers disable volumes and use a blank World. Source World overrides survive reloads, and animated presets are skipped. Locks are removed, so Setup All updates matching legacy layers.

2026.12.29: version 6.0.1

- 输出小工具支持一次清理所有视图层的无贡献灯光组。各层独立判断，只移除列表项。修复几何节点独立物体和集合输入的漏检，限制预览页码范围。
- Clean unused light group entries across all view layers in one pass. Each layer is checked independently. The preview respects page bounds and detects standalone Object and Collection inputs in Geometry Nodes.

2026.12.28: version 6.0.0

- 在独立数据层设置中，手动配置所有数据层或当前层对。可选择材质覆盖、AOV、集合可见性、通道优化和采样数。历史数据层默认锁定。
- Setup all DATA layers or just the active pair manually. Choose which settings to apply. Existing unmarked DATA layers start locked. Run Cook Nodetree separately.

2026.12.28: version 5.4.0

- 修复视图层或灯光组名称过长、含有 `--` 时的节点连线和排列问题。
- 关闭清理后，重复执行 Cook Nodetree 会复用已有节点，保留降噪节点的静音设置。

**English**

- Fixed wiring and layout for long view layer and light group names, including names containing `--`.
- With node clearing disabled, Cook Nodetree reuses existing nodes and preserves denoiser mute settings.

2026.11.17: version 5.3.0

- 新增“自动关闭默认渲染输出”，位于偏好设置 → 核心功能，默认开启。
- 创建或更新节点树后，自动关闭场景 `Save Output`，避免额外生成默认渲染文件。
- 不支持该接口的 Blender 版本自动跳过，设置项显示为不可用。

**English**

- Added **Automatically Disable Default Render Output** under Preferences → Core Function, enabled by default.
- Creating or updating the node tree automatically disables scene `Save Output`, avoiding additional default render files.
- Automatically skips unsupported Blender versions, where the preference is shown as unavailable.

---

2025.12.7: version 4.0.0
- refactored the plugin to make life easier.
- added support for putting data layers at right of the normal layers instead of putting them down. can switch back in extension preference.
- fixed the render path preset function completely, and can restore the renderfarm prepare function.
-
- 重构了插件架构。
- 新增支持将数据层放置在普通层右侧（原为下方）。可在插件偏好设置中切换回原方式。
- 彻底修复了渲染路径预设功能，并支持还原渲染农场路径设置。

---
2025.12.3: version 3.2.0
- fix for blender 5.0
-
- 支持了blender 5.0
---

2025.1.1: version 3.0.0
1. Added toggle for whether deleting all nodes in compositor or not when cooking node tree
2. Added gap offset setting for arranging node, to prevent too wide node interval
3. compositor N panel UI toggle (yes now you can show the plugin in compositor)
4. custom name suffix function, which can add custom string after file path when generating nodes. including auto-replacable tags when rendering
5. auto set data layer sample count, when generating nodes in advanced mode, auto set data layers' sample override for faster rendering
6. better crossplatform compatibility
7. optimize file folder and naming structure
-
1. 添加了是否在烘焙节点树时移除所有节点的开关
2. 添加了整理节点时的间距偏移设置，以避免过宽的节点间距
3. 合成器N面板UI开关（是的现在你可以在合成器显示本插件）
4. 自定义文件名后缀功能，可以在生成的文件名后添加自定义字符，包括渲染时可被自动替换的tag
5. 自动设置数据层采样，高级模式生成节点时会自动帮你把数据层的采样覆盖以加快渲染
6. 更好的跨平台兼容性
7. 优化了文件夹和命名架构

=========================

![屏幕截图 2024-04-29 142447](https://github.com/RolandVyens/Industrial-AOV-Connector/assets/30930721/510bc1b6-f692-4a91-8bb3-6bdf75a7ac29)

<img width="1920" height="1080" alt="屏幕截图 2025-12-07 011740" src="https://github.com/user-attachments/assets/b659234e-f0af-4ff8-94ef-8d64643e42da" />

**功能** **Features** **:**

1. 现阶段仅支持exr输出。可以选择将颜色和数据分开输出成两份文件，或将Cryptomatte再分开输出成三份文件，或者合并输出。分开输出时可以使用小体积的16位exr输出颜色aov（实用主义至上，颜色aov没有用32位的必要，当然你也可以选择用32位）
   
   Now only support exr fileoutput. The ability to seperate color and data passes into 2 separate files, or further split Cryptomatte into 3 separate files, or output to 1 single file. If seperated then it's able to use 16bit exr for color （better "Pragmatism" option, color aovs use 32 bit is a waste, but you can still choose 32 bit）

![image](https://github.com/RolandVyens/Industrial-AOV-Connector/assets/30930721/caf3b9f9-274f-4289-a4aa-5a0762e43315)
   
2. 可以一次性创建所有视图层的输出节点，也可以只创建或更新当前视图层的节点

   Can build nodetree for all viewlayers at once, or only buid or update current viewlayer's nodetree.

3. 可以选择将输出的文件保存至渲染文件夹或是各个输出子文件夹内（基于原生渲染设置里的输出路径）

   Can output to renderpath or each outputs' subfolder(based on blender render path)

![屏幕截图 2024-04-29 142814](https://github.com/RolandVyens/Industrial-AOV-Connector/assets/30930721/f95dfd18-43f4-4ebb-8763-c221330a24d2)
![屏幕截图 2024-04-29 142758](https://github.com/RolandVyens/Industrial-AOV-Connector/assets/30930721/435798e6-52e0-4e6a-82d7-3063bf12960e)

4. 可以选择是否使用降噪节点

   Can choose whether to use Denoise nodes

![image](https://github.com/RolandVyens/Industrial-AOV-Connector/assets/30930721/8ac3ee41-234b-4b69-918b-bd74fbfffa5f)
![image](https://github.com/RolandVyens/Industrial-AOV-Connector/assets/30930721/05438c57-dffb-4e71-a7ba-de449aad2017)

5. 自动排列在合成器中生成的节点树

   Auto arrange nodes generated in compositor

6. 一键删除无用的blender默认渲染文件（可选开关）

   One click remove useless default render output files (Optional)

7. 自动在输出时将数据转换成nuke标准

   In blender data conversion for nuke standard passes

   ![image](https://github.com/RolandVyens/Industrial-AOV-Connector/assets/30930721/7998260a-116f-4936-8830-bf4fca9e3936)

8. 输出艺用Depth通道，规格化为0-1的depth

   Ability to output an artistic depth channel, depth that normalized to 0-1

   ![artistic depth](https://github.com/RolandVyens/Industrial-AOV-Connector/assets/30930721/4dfc2710-e112-4b63-8a54-0c1f57aec5e8)

9. 基于视图层材质覆写的精确Depth和Pworld/Pref通道，与RGBA逐像素对应

    Accurate Depth and Pworld/Pref pass based on viewlayer material override, align with RGBA pixels

10. 假DEEP支持，可输出在nuke中使用Deep From Image节点一键生成DEEP通道的魔改z通道

    Fake DEEP support, this will output a modified Z channel for generating Deep data in nuke with Deep From Image node

11. 文件名tag功能，可以根据条件自动替换文件名

    File name prefix, which can be automatically replaced according to given conditions. 

# Minecraft 服务器管理插件

基于 AstrBot 的 Minecraft 管理插件，支持群组服管理、在线玩家列表制图、白名单管理、工程备货、坐标管理、珍珠炮落点计算等功能。

## 插件信息
- 插件名称：`astrbot_plugin_mc_admin`
- 作者：`Xc_Star`
- 当前版本：`2.7.0`
- 仓库地址：[https://github.com/Xc-Star/astrbot_plugin_mc_admin](https://github.com/Xc-Star/astrbot_plugin_mc_admin)

## 依赖与启动提醒
- 支持 OneBot（`aiocqhttp`，如 NapCat）平台，需要 AstrBot `4.30.0` 或更高版本。服务器列表使用的 `template_list` 从 `4.10.4` 起支持，RCON 密码输入遮罩从 `4.28.0` 起支持；遮罩不会加密配置文件中的密码。
- 本插件会用 **Playwright Chromium** 生成图片（如 `/list`、`/task <工程名>`、`/zz`）。
- 插件初始化时会自动检查并安装 Chromium；首次安装可能较慢，取决于网络。
- 如果依赖安装完成后 AstrBot 插件页未立即显示插件，重启 AstrBot 一般可恢复。
- 若上传工程材料文件时提示 `packetBackend` 不可用，请检查 NapCatQQ 版本与 `packetBackend` 配置。
- MCDR命令功能依赖MCDR的[CCA插件](https://github.com/Xc-Star/console_command_api)；v1.x的astrbot插件依赖v1的MCDR插件，v2.x的astrbot插件依赖v2的MCDR插件

## 注意事项
- 数据库、导出文件和生成图片保存在 `data/plugin_data/astrbot_plugin_mc_admin/`。首次启动时，若新位置没有数据库，插件会复制旧数据库，原文件不会删除；已有新数据库不会被覆盖。旧导出文件和图片不会自动迁移，仍保留在原位置。插件更新前建议备份数据，迁移期间请停止其他访问旧数据库的程序。
- 物品映射表由插件维护，随插件更新，只从插件目录读取，不属于用户数据。
- 导出材料列表功能必须 NapCat 和 Astrbot 在相同环境下，如 Astrbot 在本机 NapCat 在容器, NapCat 会读取不到本机 Astrbot 生成的xlsx文件
- `servers_config` 配置错误会导致相关命令无法连通 RCON。
- 当你的所有 MCDR 服务器都连接了 CCA 时，无需配置 `servers_config`；其他子服可在服务器列表中添加。
- 详细的配置介绍：`BVxiaciyiding`

## 功能概览
- 帮助命令
- 在线玩家列表
- 白名单管理
- 执行指令
- 珍珠炮落点计算
- 工程任务与材料备货管理（支持 txt/csv/litematic）
- 按群启用（仅配置群可触发）
- 服群聊天广播
- 服务器坐标点管理
- 背景图抽卡与原图回看
- 内置图库

## 功能示例

### 帮助命令：`mc`
![帮助命令](docs/mc.webp)

### 在线玩家列表：`list`
![在线玩家列表](docs/list.webp)

### 执行指令：`command`
![执行指令](docs/command.webp)

### 白名单管理：`wl`、`wl list`
![白名单管理](docs/wl.webp)
![白名单列表](docs/wl-list.webp)

### 珍珠炮落点计算：`zz`
![珍珠炮落点计算](docs/zz.webp)

### 工程任务：`task`
![工程任务](docs/task.webp)

## 配置说明

| 配置项 | 类型 | 默认值 | 说明                             |
|---|---|---|--------------------------------|
| `enabled_groups` | list | `[]` | 允许触发插件的群列表                     |
| `bot_prefix` | string | `bot_` | 假人前缀（白名单比对关闭时用于区分真玩家/假人）       |
| `servers_config` | template_list | `[]` | 通过「服务器列表」添加服务器，填写名称、RCON 地址、端口和密码 |
| `cca_client_url` | string | `""` | CCA Client HTTP监听地址配置，格式：`http://IP:端口,token`     |
| `enable_whitelist_compare` | bool | `false` | `/list` 是否使用白名单辅助识别真人玩家        |
| `enable_background_image` | bool | `true` | 是否启用列表背景图                      |
| `enable_background_image_random` | bool | `false` | 是否启用 `/抽卡`                     |
| `background_image_path` | string | `""` | 背景图目录，空时使用插件内置目录               |
| `enable_get_last_background_image` | bool | `false` | 是否启用 `/原图`                     |
| `enable_big_task_image` | bool | `false` | `/task <工程名>` 是否合并为单张大图        |
| `pearl_config` | string | `""` | 珍珠炮配置请使用`https://pearl.zxqblog.cn`生成或者解析后的配置文件           |
| `pearl_version` | string | `1212` | 珍珠炮计算版本（`Legacy`/`1205`/`1212`） |
| `real_red_color` | string | `红色` | 实际红色阵列名称                       |
| `real_blue_color` | string | `蓝色` | 实际蓝色阵列名称                       |
| `red_bit_count` | string | `""` | 红色阵列 TNT 位权配置（逗号分隔）            |
| `blue_bit_count` | string | `""` | 蓝色阵列 TNT 位权配置（逗号分隔）            |
| `direction_bit` | string | `""` | 方位编码映射（ESWN，逗号分隔）              |

在插件配置的「服务器列表」中点击添加条目，选择「Minecraft 服务器」，逐项填写后保存配置。原有的 JSON 服务器列表会在插件加载时自动转换；如果原 JSON 格式无效，插件会保留原配置并在日志中报错，请修正后重新加载插件。

## MC 管理面板

在 AstrBot WebUI 的插件详情页打开「MC 管理面板」，可管理工程与材料、坐标、白名单及命令日志。新增工程支持上传 `.txt`、`.csv` 和 `.litematic` 文件，单文件上限为 50 MB。工程、材料和日志按页加载；材料图标使用插件现有的图床，无法加载时显示占位符。

白名单汇总 RCON 配置和 CCA 发现的服务器，显示成功查询服务器的共同名单和差异，合并名单可按玩家名称或 UUID 搜索。UUID 来自本地缓存，可能与服务器实际 UUID 不同；未记录或存在冲突时显示为未知。服务器查询失败时整体一致性未知。新增或移除玩家会向所有服务器执行，并逐台显示回复，部分失败不会自动回滚。

`/mc command` 和 `/mcdr` 的使用记录从启用此版本开始保存，包含操作者、命令及机器人回复原文，永久保留在插件数据库中，可能包含敏感信息；请保护数据库和 Dashboard 访问权限。状态为「收到回复」不代表游戏内命令一定成功。日志保存失败时，正常命令回复会附带警告。

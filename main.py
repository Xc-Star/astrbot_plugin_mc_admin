import asyncio
import sqlite3
import sys

import astrbot.api.message_components as Comp
from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register
from astrbot.core import AstrBotConfig

from .utils.command.main import CommandUtils
from .utils.command_log import CommandLog
from .utils.config_utils.container import (
    TaskTempCache,
    get_service,
    init_container,
)
from .utils.db import DbUtils
from .utils.decorators import in_enabled_groups, requires_enabled
from .utils.project_view_api import ProjectViewApi
from .utils.view_api import ViewApi
from .utils.whitelist_view_api import WhitelistViewApi


# TODO: 区块回档
# TODO: 镜像同步
# TODO: 大模型自动生成命令，适配carpet
@register(
    "astrbot_plugin_mc_admin",
    "Xc_Star",
    "这是 Minecraft 服务器 的管理插件，支持群组服，RCON命令，list，珍珠炮落点计算，服务器工程坐标，备货清单，白名单管理等功能",
    "2.7.0",
    "https://github.com/Xc-Star/astrbot_plugin_mc_admin",
)
class McAdminPlugin(Star):
    def __init__(self, context: Context, config: AstrBotConfig):

        super().__init__(context)
        # 初始化容器
        self.config = config
        # 初始化 DI 依赖
        init_container(config, context)

        # 连接数据库
        self.db_util = get_service(DbUtils)
        self.command_utils = get_service(CommandUtils)
        self.task_temp = get_service(TaskTempCache)
        database_path = (
            self.db_util.get_conn().execute("PRAGMA database_list").fetchone()[2]
        )
        self.command_log = CommandLog(database_path)
        try:
            self.command_log.initialize()
        except sqlite3.Error as error:
            logger.error("Failed to initialize command log: %s", error)
        self.view_api = ViewApi(context, self.command_log.database_path)
        self.project_view_api = ProjectViewApi(
            context, self.command_log.database_path, self.command_utils.task_utils
        )
        self.whitelist_view_api = WhitelistViewApi(
            context, self.command_log.database_path, self.command_utils.config_utils
        )
        self.view_api.register()
        self.project_view_api.register()
        self.whitelist_view_api.register()

    async def initialize(self):
        """可选择实现异步的插件初始化方法，当实例化该插件类之后会自动调用该方法。"""
        # 检查并安装 Playwright Chromium
        await self._ensure_playwright_installed()

    # @filter.command("test")
    async def test(self, event: AstrMessageEvent):
        yield event.plain_result("test")

    @filter.command("mc")
    @in_enabled_groups()
    async def mc(self, event: AstrMessageEvent):
        msg = event.message_str
        if msg.split()[:2] == ["mc", "command"]:
            result = await self._run_logged_command(event, "mc_command")
        else:
            result = await self.command_utils.mc(msg, event)
        if result["type"] == "image":
            yield event.image_result(result["msg"])
        else:
            yield event.plain_result(result["msg"])

    @filter.command("mcdr")
    @in_enabled_groups()
    async def mcdr(self, event: AstrMessageEvent):
        logger.info(f"开始执行mcdr命令: {event.message_str}")
        result = await self._run_logged_command(event, "mcdr")
        yield event.plain_result(result["msg"])

    async def _run_logged_command(self, event: AstrMessageEvent, command_type: str):
        parts = event.message_str.split()
        server_index = 2 if command_type == "mc_command" else 1
        server_name = parts[server_index] if len(parts) > server_index else ""
        entry_id = None
        log_failed = False
        try:
            entry_id = await asyncio.to_thread(
                self.command_log.start,
                str(event.get_platform_name()),
                str(event.get_group_id()),
                str(event.get_sender_id()),
                str(event.get_sender_name()),
                command_type,
                server_name,
                event.message_str,
            )
        except (sqlite3.Error, OSError) as error:
            logger.error("Failed to create command log entry: %s", error)
            log_failed = True

        try:
            if command_type == "mc_command":
                result = await self.command_utils.mc(event.message_str, event)
            else:
                result = await self.command_utils.mcdr(event.message_str, event)
        except Exception:
            if entry_id is not None:
                try:
                    await asyncio.to_thread(
                        self.command_log.finish, entry_id, "failed", ""
                    )
                except (sqlite3.Error, OSError) as error:
                    logger.error("Failed to update command log entry: %s", error)
            raise

        if entry_id is not None:
            try:
                status = "replied" if event.is_admin() else "denied"
                await asyncio.to_thread(
                    self.command_log.finish, entry_id, status, result["msg"]
                )
            except (sqlite3.Error, OSError) as error:
                logger.error("Failed to update command log entry: %s", error)
                log_failed = True
        if log_failed:
            result["msg"] += "\n警告：命令使用日志保存失败。"
        return result

    @filter.command("say")
    @in_enabled_groups()
    async def say(self, event: AstrMessageEvent):
        # msg移除最前面的"say "指令部分
        logger.info(f"开始执行say命令: {event.message_str}")
        msg = event.message_str.removeprefix("say ").strip()
        sender_name = event.get_sender_name()
        send_msg = f"{sender_name}: {msg}"
        await self.command_utils.broadcast_msg(send_msg)
        yield event.plain_result("帮你发过去了喵~")

    @filter.command("loc")
    @in_enabled_groups()
    async def loc(self, event: AstrMessageEvent):
        logger.info(f"开始执行loc命令: {event.message_str}")
        msg = event.message_str
        result = await self.command_utils.loc(msg)
        if result["type"] == "image":
            yield event.image_result(result["msg"])
        else:
            yield event.plain_result(result["msg"])

    @filter.command("list")
    @in_enabled_groups()
    async def list_players(self, event: AstrMessageEvent):
        logger.info("开始执行list命令")
        result = await self.command_utils.list_players()
        yield event.image_result(result)

    @filter.command("原图")
    @in_enabled_groups()
    @requires_enabled(
        "enable_get_last_background_image",
        "获取原图功能暂未启用",
        allow_admin_bypass=True,
    )
    async def get_background_image(self, event: AstrMessageEvent):
        logger.info("开始执行获取原图命令")
        yield event.image_result(self.command_utils.get_image())

    @filter.command("原图u")
    @in_enabled_groups()
    @requires_enabled(
        "enable_get_last_background_image",
        "获取原图功能暂未启用",
        allow_admin_bypass=True,
    )
    async def get_background_image_url(self, event: AstrMessageEvent):
        logger.info("开始执行获取原图命令")
        yield event.plain_result(self.command_utils.get_image())

    @filter.command("抽卡")
    @in_enabled_groups()
    @requires_enabled(
        "enable_background_image_random", "抽卡功能暂未启用", allow_admin_bypass=True
    )
    async def get_random_image(self, event: AstrMessageEvent):
        logger.info("开始执行抽卡命令")
        yield event.image_result(
            await asyncio.to_thread(self.command_utils.get_random_image)
        )

    @filter.command("task")
    @in_enabled_groups()
    async def task(self, event: AstrMessageEvent):
        logger.info(f"开始执行task命令: {event.message_str}")
        msg = event.message_str
        result = await self.command_utils.task(msg, event)
        if result["type"] == "text":
            yield event.plain_result(result["msg"])
        elif result["type"] == "image":
            yield event.image_result(result["msg"])
        elif result["type"] == "image_list":
            assert isinstance(result["msg"], list)
            for img in result["msg"]:
                yield event.image_result(img)
        elif result["type"] == "file":
            chain = [
                Comp.File(file=result.get("file_path"), name=result.get("file_name"))
            ]
            yield event.chain_result(chain)

    @filter.event_message_type(filter.EventMessageType.ALL)
    @in_enabled_groups()
    async def on_all_message(self, event: AstrMessageEvent):
        if f"{event.get_group_id()}_{event.get_sender_id()}" not in self.task_temp:
            return
        res = await self.command_utils.material(event)
        if res:
            yield event.plain_result(res)

    @filter.command("zz")
    @in_enabled_groups()
    async def zz(self, event: AstrMessageEvent):
        logger.info("开始执行珍珠炮计算命令")
        msg = event.message_str
        res = await self.command_utils.zz(msg)
        if res["type"] == "text":
            yield event.plain_result(res["msg"])
        elif res["type"] == "image":
            yield event.image_result(res["msg"])

    @filter.command("wiki")
    @in_enabled_groups()
    async def wiki(self, event: AstrMessageEvent):
        logger.info(f"开始执行wiki命令: {event.message_str}")
        question = event.message_str.removeprefix("wiki").strip()
        if not question:
            logger.warning("wiki命令未输入问题")
            yield event.plain_result("请输入要查询的内容喵~\n用法: wiki <问题>")
            return
        yield event.plain_result("等我查查喵~")
        result = await self.command_utils.wiki(question)
        yield event.plain_result(result["msg"])

    async def _ensure_playwright_installed(self):
        """确保 Playwright Chromium 已安装

        该方法会检查并自动安装 Playwright Chromium 浏览器。
        如果已安装，会快速跳过；如果未安装，会自动执行安装命令。
        """
        logger.info("检查 Playwright Chromium 是否已安装...")

        # 直接执行 playwright install chromium 命令
        # Playwright 会检查是否已安装，如果已安装会立即返回
        logger.warning("正在检查并安装 Playwright Chromium...")
        logger.warning("注意：如果未安装，首次安装可能需要几分钟时间，请耐心等待...")

        try:
            # 执行 playwright install chromium 命令
            process = await asyncio.create_subprocess_exec(
                sys.executable,
                "-m",
                "playwright",
                "install",
                "chromium",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
            )

            assert process.stdout is not None
            installed = False
            async for line in process.stdout:
                output = line.decode().strip()
                logger.info(output)
                # 检查是否显示已安装的消息
                if "is already installed" in output.lower() or "已经安装" in output:
                    installed = True

            await process.wait()

            if process.returncode != 0:
                logger.error(
                    f"安装 Playwright Chromium 失败，错误码: {process.returncode}"
                )
                logger.error("请手动执行: playwright install chromium")
            else:
                if installed:
                    logger.info("Playwright Chromium 已安装")
                else:
                    logger.info("Playwright Chromium 安装成功")
        except FileNotFoundError:
            logger.error("未找到 playwright 命令，请先安装: pip install playwright")
        except Exception as install_error:
            logger.error(f"安装 Playwright Chromium 时出错: {install_error}")
            logger.error("请手动执行: playwright install chromium")

    async def terminate(self):
        """可选择实现异步的插件销毁方法，当插件被卸载/停用时会调用。"""
        self.task_temp.clear()
        # 关闭 browser 实例（使用 ImageUtils 的，TaskUtils 只是转发）
        await self.command_utils.image_utils.close_browser()
        # 关闭 Wiki HTTP 客户端
        if self.command_utils.wiki_utils:
            await self.command_utils.wiki_utils.close()
        if self.command_utils.whitelist_utils:
            await self.command_utils.whitelist_utils.close()
        # 关闭数据库连接
        self.db_util.close()

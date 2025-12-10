import asyncio
import aiohttp
import tempfile
from typing import Optional, Dict, Any, List
from urllib.parse import quote
import os
from pathlib import Path
from datetime import datetime

from astrbot.api import AstrBotConfig, logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register

# 插件数据目录
PLUGIN_DATA_DIR = Path("data", "plugins_data", "astrbot_transport")
PLUGIN_DATA_DIR.mkdir(parents=True, exist_ok=True)

# 地铁插件相关常量
TEXT_COLOR = (51, 51, 51)
TITLE_COLOR = (0, 102, 204)
PRICE_COLOR = (220, 20, 60)
LINE_COLOR = (34, 139, 34)
STATION_COLOR = (75, 0, 130)
VIA_STATION_COLOR = (255, 140, 0)
LABEL_COLOR = (105, 105, 105)

@register(
    "astrbot_plugin_transport",
    "柠柚",
    "综合交通查询插件，支持车站大屏信息查询和地铁换乘路线查询",
    "1.0.1",
)
class TransportPlugin(Star):
    """
    AstrBot 综合交通查询插件。
    """

    def __init__(self, context: Context, config: AstrBotConfig):
        super().__init__(context, config)
        self.config = config
        
        # 车站配置
        self.chezhan_api_url = getattr(config, "chezhan_api_url", "https://api.nycnm.cn/API/chezhan_dp.php")
        self.chezhan_type = getattr(config, "chezhan_type", "image")
        
        # 地铁配置
        self.ditie_api_url = getattr(config, "ditie_api_url", "https://api.nycnm.cn/API/ditie.php")
        self.ditie_type = getattr(config, "ditie_type", "image")
        self.ditie_hh = getattr(config, "ditie_hh", "\\n")
        
        # 机票配置
        self.jipiao_api_url = getattr(config, "jipiao_api_url", "https://api.nycnm.cn/API/zuidijipiao.php")
        self.jipiao_type = getattr(config, "jipiao_type", "image")
        
        # 通用配置
        self.api_key = getattr(config, "api_key", "")
        self.timeout = getattr(config, "timeout", 30)
        
        logger.info("交通查询插件已初始化")

    # ================= 车站查询相关 =================

    @filter.command("chezhan", alias={"车站", "车站查询", "列车", "火车站"})
    async def query_chezhan(self, event: AstrMessageEvent):
        """
        查询车站列车信息
        用法: /车站 站名
        例如: /车站 杭州东站
        """
        message_text = event.get_message_str()
        logger.info(f"收到车站查询命令: {message_text}")
        
        parts = message_text.strip().split()
        
        if len(parts) < 2:
            help_text = """❌ 参数不足！

📝 正确用法: /车站 站名

📋 使用示例:
• /车站 杭州东站
• /车站 上海虹桥站  
• /车站 北京南站

💡 提示: 输入 /车站帮助 查看详细使用说明"""
            await event.send(help_text)
            return
        
        tokens = parts[1:]
        station_parts: List[str] = []
        count_arg = None
        for t in tokens:
            tl = t.strip()
            if tl.lower() in {"json", "image", "text"}:
                continue
            elif tl.startswith("type="):
                continue
            elif tl.startswith("page=") or tl.startswith("count=") or tl.startswith("pages="):
                count_arg = tl.split("=", 1)[1].strip()
            elif tl.isdigit():
                count_arg = tl
            else:
                station_parts.append(tl)
        station_name = " ".join(station_parts) if station_parts else " ".join(tokens)
        type_arg = self.chezhan_type
        count = 1
        try:
            if count_arg:
                count = max(1, min(10, int(count_arg)))
        except Exception:
            count = 1
        logger.info(f"查询车站: {station_name}")
        
        try:
            sent_any = False
            for idx in range(count):
                page_val = str(idx + 1) if type_arg == "text" else ""
                result = await self._request_station(station_name, type_arg, page_val)
                if result and isinstance(result, dict) and result.get("image_path"):
                    yield event.image_result(result["image_path"])
                    try:
                        os.unlink(result["image_path"])
                    except:
                        pass
                    sent_any = True
                elif result and isinstance(result, dict) and result.get("train_data"):
                    train_data = result["train_data"]
                    text_result = f"🚄 {station_name} 列车信息（第{idx+1}页）\n\n"
                    for i, train in enumerate(train_data[:10], 1):
                        text_result += f"{i}. 车次: {train.get('train_number', 'N/A')}\n"
                        text_result += f"   出发地: {train.get('departure', 'N/A')} → 目的地: {train.get('destination', 'N/A')}\n"
                        text_result += f"   出发时间: {train.get('departure_time', 'N/A')}\n"
                        text_result += f"   候车室: {train.get('waiting_room', 'N/A')}\n"
                        text_result += f"   状态: {train.get('status', 'N/A')}\n\n"
                    yield event.plain_result(text_result)
                    sent_any = True
            if not sent_any:
                error_msg = f"""❌ 未找到 {station_name} 的列车信息

🔍 可能的原因:
• 站名输入有误，请检查拼写
• 该车站可能不存在或暂无列车信息
• 当前时间段可能没有列车班次

💡 建议:
• 尝试使用车站的完整名称（如：杭州东站）
• 确认车站名称是否正确
• 输入 /车站帮助 查看使用说明"""
                yield event.plain_result(error_msg)
                
        except Exception as e:
            logger.error(f"查询车站信息时发生错误: {e}")
            error_msg = f"""❌ 查询失败: {str(e)}

🔧 可能的解决方案:
• 检查网络连接是否正常
• 稍后重试查询
• 确认输入的车站名称是否正确

💬 如果问题持续存在，请联系管理员"""
            yield event.plain_result(error_msg)

    @filter.command("help_chezhan", alias={"车站帮助", "列车帮助"})
    async def show_chezhan_help(self, event: AstrMessageEvent):
        """显示车站查询帮助信息"""
        help_text = """🚄 车站大屏查询插件使用说明

【基础指令】
/车站 车站名 - 查询指定车站的列车信息
/车站帮助 - 显示此帮助信息

【使用示例】
/车站 长春
/车站 北京南
/车站 上海虹桥

【功能说明】
• 实时查询车站列车信息
• 显示车次、出发地、目的地、时间、状态等信息
• 以图片形式展示，类似车站大屏显示

【注意事项】
• 请输入准确的车站名称
• 数据来源于实时接口，可能存在延迟
• 如遇问题请联系管理员"""

        yield event.plain_result(help_text)

    async def _request_station(self, station_name: str, rtype: str, page: str) -> Optional[Dict[str, Any]]:
        try:
            encoded_station = quote(station_name)
            url = f"{self.chezhan_api_url}?msg={encoded_station}&apikey={self.api_key}"
            if rtype:
                url += f"&type={quote(rtype)}"
            if page and rtype == "text":
                url += f"&page={quote(page)}"
            async with aiohttp.ClientSession() as session:
                async with session.get(url, timeout=aiohttp.ClientTimeout(total=self.timeout)) as response:
                    ct = response.headers.get("Content-Type", "")
                    if rtype == "image" and response.status == 200:
                        data = await response.read()
                        suffix = ".png" if "png" in ct else ".jpg" if ("jpeg" in ct or "jpg" in ct) else ".img"
                        temp_file = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
                        temp_file.write(data)
                        temp_file.close()
                        return {"image_path": temp_file.name}
                    if response.status == 200 and (rtype == "text" or not rtype):
                        data = await response.read()
                        content = data.decode("utf-8", errors="ignore")
                        if not content or content.strip() == "":
                            return None
                        if "错误" in content or "失败" in content or "未找到" in content:
                            return None
                        parsed_data = self._parse_station_data(content)
                        if not parsed_data:
                            return None
                        return {"train_data": parsed_data}
                    else:
                        return None
        except asyncio.TimeoutError:
            return None
        except Exception:
            return None

    def _parse_station_data(self, content: str) -> List[Dict[str, Any]]:
        """
        解析车站数据
        """
        try:
            trains = []
            lines = content.strip().split('\n')
            
            current_train = {}
            for line in lines:
                line = line.strip()
                if not line:
                    continue
                
                # 解析车站名
                if line.startswith('车站：'):
                    continue
                
                # 解析车次信息
                if '车次号：' in line:
                    if current_train:
                        trains.append(current_train)
                        current_train = {}
                    
                    parts = line.split('车次号：')
                    if len(parts) > 1:
                        current_train['train_number'] = parts[1].strip()
                
                elif '出发地：' in line and '目的地：' in line:
                    parts = line.split('|')
                    for part in parts:
                        part = part.strip()
                        if '出发地：' in part:
                            current_train['departure'] = part.replace('出发地：', '').strip()
                        elif '目的地：' in part:
                            current_train['destination'] = part.replace('目的地：', '').strip()
                
                elif '出发时间：' in line:
                    current_train['departure_time'] = line.replace('出发时间：', '').strip()
                
                elif '候车室/检票口：' in line:
                    current_train['waiting_room'] = line.replace('候车室/检票口：', '').strip()
                
                elif '状态：' in line:
                    current_train['status'] = line.replace('状态：', '').strip()
            
            if current_train:
                trains.append(current_train)
            
            return trains
            
        except Exception as e:
            logger.error(f"解析车站数据时发生错误: {e}")
            return []

    # ================= 地铁查询相关 =================

    @filter.command("ditie", alias={"地铁", "地铁查询", "换乘", "地铁换乘"})
    async def query_ditie(self, event: AstrMessageEvent):
        """
        查询地铁换乘路线
        用法: /地铁 城市 起点 终点
        例如: /地铁 杭州 萧山国际机场 龙翔桥
        """
        message_text = event.get_message_str()
        logger.info(f"收到地铁查询命令: {message_text}")
        
        parts = message_text.strip().split()
        
        if len(parts) < 4:
            error_msg = """❌ 参数不足！

📝 正确用法: /地铁 城市 起点 终点

📋 使用示例:
• /地铁 杭州 萧山国际机场 龙翔桥
• /地铁 上海 人民广场 陆家嘴
• /地铁 北京 天安门东 三里屯

🌍 支持城市: 杭州、上海、北京、广州、深圳、南京、武汉、成都、西安、天津等

💡 提示: 输入 /地铁帮助 查看详细使用说明"""
            await event.send(error_msg)
            return
        
        city = parts[1]
        go = parts[2]
        to = parts[3]
        plan_index = 1
        if len(parts) >= 5:
            try:
                num = int(parts[4])
                if num >= 1:
                    plan_index = num
            except Exception:
                pass
        
        logger.info(f"查询参数 - 城市: {city}, 起点: {go}, 终点: {to}")
        
        try:
            if str(self.ditie_type).lower() == "image":
                image_path = await self._query_route_image(city, go, to, plan_index)
                if image_path:
                    yield event.image_result(image_path)
                    try:
                        os.unlink(image_path)
                    except:
                        pass
                else:
                    # Fallback to text if image fails or not found? 
                    # Original logic fell back to text.
                    route_data = await self._query_route(city, go, to, plan_index)
                    if route_data:
                        text_result = "\n".join([item.get('text', '') for item in route_data])
                        yield event.plain_result(f"📍 {city}地铁换乘路线\n从 {go} 到 {to}\n\n{text_result}")
                    else:
                        error_msg = self._get_ditie_error_msg(city, go, to)
                        yield event.plain_result(error_msg)
            else:
                route_data = await self._query_route(city, go, to, plan_index)
                if route_data:
                    text_result = "\n".join([item.get('text', '') for item in route_data])
                    yield event.plain_result(f"📍 {city}地铁换乘路线\n从 {go} 到 {to}\n\n{text_result}")
                else:
                    error_msg = self._get_ditie_error_msg(city, go, to)
                    yield event.plain_result(error_msg)
                
        except Exception as e:
            logger.error(f"查询地铁路线时发生错误: {e}")
            error_msg = f"""❌ 查询失败: {str(e)}

🔧 可能的解决方案:
• 检查网络连接是否正常
• 稍后重试查询
• 确认输入的城市和站点名称是否正确

💬 如果问题持续存在，请联系管理员"""
            yield event.plain_result(error_msg)

    def _get_ditie_error_msg(self, city, go, to):
        return f"""❌ 未找到从 {go} 到 {to} 的地铁路线

🔍 可能的原因:
• 站点名称输入有误，请检查拼写
• 该城市({city})可能不支持或站点不存在
• 起点和终点之间没有直达或换乘路线

💡 建议:
• 尝试使用站点的完整名称
• 确认城市名称是否正确
• 输入 /地铁帮助 查看支持的城市列表"""

    @filter.command("help_ditie", alias={"地铁帮助", "换乘帮助"})
    async def show_ditie_help(self, event: AstrMessageEvent):
        """显示地铁查询插件帮助信息"""
        help_text = """
🚇 地铁换乘查询插件帮助

📝 使用方法:
• /地铁 城市 起点 终点 [方案号]
• /地铁查询 城市 起点 终点 [方案号]
• /换乘 城市 起点 终点 [方案号]

📋 使用示例:
• /地铁 杭州 萧山国际机场 龙翔桥 2  （选择第2个方案）
• /地铁 上海 人民广场 陆家嘴      （不写数字默认第1个方案）
• /换乘 北京 天安门东 三里屯 3

🌍 支持城市:
• 杭州、上海、北京、广州、深圳
• 南京、武汉、成都、西安、天津等

💡 说明:
• 城市参数为必填项，请确保输入正确的城市名称
• 支持站点名称的模糊匹配
• 返回格式由配置的 default_type 决定，可选 text、image
• 当选择 image 时，直接使用接口返回的图片

❓ 其他命令:
• /地铁帮助 - 显示此帮助信息
        """
        yield event.plain_result(help_text.strip())

    async def _query_route(self, msg: str, go: str, to: str, plan_index: int = 1) -> Optional[List[Dict[str, Any]]]:
        try:
            encoded_msg = quote(msg)
            encoded_go = quote(go)
            encoded_to = quote(to)
            
            url = f"{self.ditie_api_url}?msg={encoded_msg}&go={encoded_go}&to={encoded_to}&type=text&hh={quote(self.ditie_hh)}&n={plan_index}"
            if self.api_key:
                url += f"&apikey={self.api_key}"
            
            logger.info(f"请求URL: {url}")
            
            async with aiohttp.ClientSession() as session:
                async with session.get(url, timeout=aiohttp.ClientTimeout(total=self.timeout)) as response:
                    if response.status == 200:
                        text_data = await response.text()
                        logger.info(f"API返回文本: {text_data}")
                        if text_data:
                            return [{"text": text_data, "color": TEXT_COLOR}]
                        else:
                            return None
                    else:
                        logger.error(f"API请求失败，状态码: {response.status}")
                        return None
                        
        except asyncio.TimeoutError:
            logger.error("API请求超时")
            return None
        except Exception as e:
            logger.error(f"查询地铁路线时发生错误: {e}")
            return None

    async def _query_route_image(self, msg: str, go: str, to: str, plan_index: int = 1) -> Optional[str]:
        try:
            encoded_msg = quote(msg)
            encoded_go = quote(go)
            encoded_to = quote(to)
            url = f"{self.ditie_api_url}?msg={encoded_msg}&go={encoded_go}&to={encoded_to}&type=image&n={plan_index}"
            if self.api_key:
                url += f"&apikey={self.api_key}"
            logger.info(f"请求URL(图片): {url}\n")
            async with aiohttp.ClientSession() as session:
                async with session.get(url, timeout=aiohttp.ClientTimeout(total=self.timeout)) as response:
                    if response.status == 200:
                        content_type = response.headers.get("Content-Type", "")
                        data = await response.read()
                        if not data:
                            return None
                        suffix = ".png" if "png" in content_type.lower() else ".jpg" if ("jpeg" in content_type.lower() or "jpg" in content_type.lower()) else ".img"
                        temp_file = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
                        temp_file.write(data)
                        temp_file.close()
                        logger.info(f"接口图片获取成功: {temp_file.name}")
                        return temp_file.name
                    else:
                        logger.error(f"API请求失败(图片)，状态码: {response.status}")
                        return None
        except asyncio.TimeoutError:
            logger.error("API请求超时(图片)")
            return None
        except Exception as e:
            logger.error(f"获取图片时发生错误: {e}")
            return None

    # ================= 机票查询相关 =================
    
    @filter.command("jipiao", alias={"机票", "特价机票", "最低机票", "查机票"})
    async def query_jipiao(self, event: AstrMessageEvent):
        """
        查询最低机票信息
        用法: /机票 出发地 目的地
        例如: /机票 北京 上海
        """
        message_text = event.get_message_str()
        logger.info(f"收到机票查询命令: {message_text}")
        
        parts = message_text.strip().split()
        
        if len(parts) < 3:
            help_text = """❌ 参数不足！

📝 正确用法: /机票 出发地 目的地

📋 使用示例:
• /机票 北京 上海
• /机票 杭州 广州
• /机票 深圳 成都

💡 提示: 输入 /机票帮助 查看详细使用说明"""
            await event.send(help_text)
            return
        
        start_city = parts[1]
        end_city = parts[2]
        
        logger.info(f"查询机票: {start_city} -> {end_city}")
        
        try:
            if str(self.jipiao_type).lower() == "image":
                image_path = await self._request_jipiao(start_city, end_city, "image")
                if image_path and isinstance(image_path, str):
                    yield event.image_result(image_path)
                    try:
                        os.unlink(image_path)
                    except:
                        pass
                else:
                    # 图片获取失败，尝试文本
                     text_result = await self._request_jipiao(start_city, end_city, "text")
                     if text_result and isinstance(text_result, str):
                         yield event.plain_result(f"✈️ {start_city} ➔ {end_city} 机票信息\n\n{text_result}")
                     else:
                         yield event.plain_result(self._get_jipiao_error_msg(start_city, end_city))
            else:
                text_result = await self._request_jipiao(start_city, end_city, "text")
                if text_result and isinstance(text_result, str):
                    yield event.plain_result(f"✈️ {start_city} ➔ {end_city} 机票信息\n\n{text_result}")
                else:
                    yield event.plain_result(self._get_jipiao_error_msg(start_city, end_city))
                    
        except Exception as e:
            logger.error(f"查询机票信息时发生错误: {e}")
            error_msg = f"""❌ 查询失败: {str(e)}

🔧 可能的解决方案:
• 检查网络连接是否正常
• 稍后重试查询
• 确认输入的城市名称是否正确"""
            yield event.plain_result(error_msg)

    @filter.command("help_jipiao", alias={"机票帮助"})
    async def show_jipiao_help(self, event: AstrMessageEvent):
        """显示机票查询帮助信息"""
        help_text = """✈️ 最低机票查询插件使用说明

【基础指令】
/机票 出发地 目的地 - 查询最低价机票信息
/机票帮助 - 显示此帮助信息

【使用示例】
/机票 北京 上海
/机票 杭州 广州
/机票 深圳 成都

【功能说明】
• 实时查询两地之间的最低机票价格
• 支持返回图片或文本格式（可在配置中修改）

【注意事项】
• 请输入准确的城市名称（不带"市"字可能更准确）
• 数据来源于实时接口，仅供参考"""
        yield event.plain_result(help_text)

    def _get_jipiao_error_msg(self, start, end):
        return f"""❌ 未找到 {start} 到 {end} 的机票信息

🔍 可能的原因:
• 城市名称输入有误
• 该航线可能不存在或暂无数据
• 接口暂时无法访问

💡 建议:
• 尝试使用城市的常用名称
• 确认城市名称是否正确"""

    async def _request_jipiao(self, start: str, end: str, fmt: str) -> Optional[str]:
        try:
            encoded_start = quote(start)
            encoded_end = quote(end)
            url = f"{self.jipiao_api_url}?start={encoded_start}&end={encoded_end}&format={fmt}"
            if self.api_key:
                url += f"&apikey={self.api_key}"
                
            logger.info(f"请求机票URL: {url}")
            
            async with aiohttp.ClientSession() as session:
                async with session.get(url, timeout=aiohttp.ClientTimeout(total=self.timeout)) as response:
                    if response.status != 200:
                        return None
                        
                    ct = response.headers.get("Content-Type", "")
                    
                    if fmt == "image":
                        data = await response.read()
                        # 简单的检查，如果返回太小可能是错误信息
                        if len(data) < 100:
                             try:
                                 content = data.decode("utf-8", errors="ignore")
                                 if "错误" in content or "失败" in content:
                                     return None
                             except:
                                 pass
                                 
                        suffix = ".png" if "png" in ct else ".jpg" if ("jpeg" in ct or "jpg" in ct) else ".img"
                        temp_file = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
                        temp_file.write(data)
                        temp_file.close()
                        return temp_file.name
                    else:
                        text = await response.text()
                        if not text or "错误" in text or "失败" in text:
                            return None
                        return text.strip()
        except Exception as e:
            logger.error(f"请求机票接口失败: {e}")
            return None

    async def terminate(self):
        """插件终止时的清理工作"""
        logger.info("交通查询插件已终止")

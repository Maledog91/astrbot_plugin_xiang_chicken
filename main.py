import base64, json, time, aiohttp, asyncio, re, os, random, io, shutil, html, uuid
from PIL import Image
from pathlib import Path
from astrbot.api import logger
from astrbot.api.event import filter, AstrMessageEvent
from astrbot.api.star import Context, Star, register

CACHE_DIR = Path(__file__).parent / "cache"

@register("小祥找鸡", "蓝色健达奇趣蛋", "引用图片进行识图并提取社交账号，支持X与Kemono反查及看图功能。", "v1.0.2")
class FindChicken(Star):
    def __init__(self, context: Context, config: dict = None):
        super().__init__(context)
        cfg = config or {}
        
        def to_list(val):
            if val is None: return []
            if isinstance(val, list): return [str(x).strip() for x in val if str(x).strip()]
            if isinstance(val, str): return [x.strip() for x in re.split(r'[,，\s|]+', val) if x.strip()]
            return []

        self.commands = to_list(cfg.get("command", ["小祥找鸡"])) or ["小祥找鸡"]
        self.look_cmds = to_list(cfg.get("look_cmd", ["小祥看图"])) or ["小祥看图"]
        self.api_key = str(cfg.get("serpapi_key", "")).strip()
        self.ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/124.0.0.0"
        
        self.hl = "zh-cn"
        self.country = "at"
        self.safe = "off"
        
        self.enable_look_pic = bool(cfg.get("enable_look_pic", False))
        self.look_pic_timeout = int(cfg.get("look_pic_timeout", 300))
        self.search_cooldown_time = int(cfg.get("search_cooldown", 10))
        self.auto_recall_time = int(cfg.get("auto_recall_time", 60))

        self.enable_whitelist = bool(cfg.get("enable_whitelist", True))
        self.group_whitelist = set(to_list(cfg.get("group_whitelist", "")))
        self.look_pic_blacklist = set(to_list(cfg.get("look_pic_blacklist", "")))
        self.disabled_groups = set(to_list(cfg.get("disabled_groups", "")))

        self.look_pic_auth = {}
        self.search_cooldown = {}

        # FxTwitter 网络容错：默认自动重试 + 换直连会话 + Jina 兜底
        self.fx_bases = to_list(cfg.get("fxtwitter_bases", "")) or ["https://api.fxtwitter.com"]
        self.fx_timeout = max(5, int(cfg.get("fxtwitter_timeout", 12) or 12))
        self.fx_retries = max(1, int(cfg.get("fxtwitter_retries", 2) or 2))
        self.fx_jina_fallback = bool(cfg.get("fxtwitter_jina_fallback", True))
        self.fx_cache = {}
        self.fx_down_until = 0.0

        # X 原帖核对 & 看图备用源
        self.verify_candidates = max(1, int(cfg.get("verify_candidates", 3) or 3))
        self.verify_media_limit = max(1, int(cfg.get("verify_media_limit", 10) or 10))
        self.verify_hash_threshold = max(1, int(cfg.get("verify_hash_threshold", 20) or 20))
        self.nitter_hosts = to_list(cfg.get("nitter_hosts", "")) or [
            "https://teapawt.org",
            "https://ruf.st",
            "https://nitter.netbub.com",
        ]
        
        p_cfg = cfg.get("prompt_settings", cfg)
        self.prompt_borrow = self._get_prompt_str(p_cfg, "prompt_borrow", "该用户试图白嫖别人查出来的照片。请结合丰川祥子高傲冷漠的客服人设，嘲讽他连找图都要蹭别人，是个满脑子只想着自己的伸手党。绝对不要使用脏字。")
        self.prompt_used = self._get_prompt_str(p_cfg, "prompt_used", "用户看完了还要继续索取。请结合丰川祥子阴阳怪气的语气，嘲讽他贪得无厌、欲求不满，这副贪心的嘴脸真难看。")
        self.prompt_expired = self._get_prompt_str(p_cfg, "prompt_expired", "用户超时未看。请用丰川祥子冷漠的语气，嘲讽他连看个图都磨磨唧唧，暗示他连自己的欲望都管理不好。")
        self.prompt_cooldown = self._get_prompt_str(p_cfg, "prompt_cooldown", "用户急躁连发。请用丰川祥子高傲的语气，嘲讽他急不可耐，毫无优雅可言。")
        self.prompt_group_disabled = self._get_prompt_str(p_cfg, "prompt_group_disabled", "在禁用群找图。请用丰川祥子冷漠的语气，告诉他规矩就是规矩，这里不是垃圾场，让他离开。")
        self.prompt_look_disabled = self._get_prompt_str(p_cfg, "prompt_look_disabled", "未开启看图。请结合丰川祥子高高在上的语气，冷漠地俯视他，暗示他满脑子都是下贱废料。")
        self.prompt_no_reply = self._get_prompt_str(p_cfg, "prompt_no_reply", "用户未引用原消息。请用丰川祥子冷漠的语气，嘲讽他连最基本的规则都不懂，缺乏常识。")

        self.no_auth_msgs = ["贵安。真是高高在上呢，连自己动手的勇气都没有，只配捡别人剩下的图吗？", "你这个人，脑子里只想着自己呢。白嫖别人查出来的东西，不觉得可悲吗？"]
        self.already_used_msgs = ["贪得无厌也该有个限度吧？看过了还来要，真是难看的嘴脸。", "满脑子只想着自己的欲望，软弱的你真是没救了。"]
        self.expired_msgs = ["连看个图都磨磨唧唧，活该错过。", "贵安。超时了。你连管理自己欲望的能力都没有吗？"]
        self.disabled_msgs = ["规矩就是规矩。这里不是垃圾桶。"]
        self.look_pic_msgs = ["满脑子都是下贱废料，真是不堪入目。"]
        self.no_reply_msgs = ["连最基本的引用规矩都不懂，缺乏教养。"]
        
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        for f in CACHE_DIR.glob("*"):
            try:
                if f.is_file(): f.unlink()
                else: shutil.rmtree(f)
            except: pass

    def _get_prompt_str(self, p_cfg, key, default_str):
        val = p_cfg.get(key, [])
        if isinstance(val, list):
            return " ".join([str(x) for x in val if str(x).strip()]) or default_str
        return str(val) if val else default_str

    async def get_smart_roast(self, event, default_msgs, prompt_text):
        try:
            provider = self.context.get_using_provider()
            if provider:
                final_prompt = f"{prompt_text} 请结合你当前的人设，发挥创造力，每次生成的词句必须完全不同！直接输出嘲讽的话，绝不要带解释、不要有引号，严格控制在40字以内。"
                resp = await provider.text_chat(prompt=final_prompt, session_id=event.session_id)
                if resp and resp.completion_text:
                    text = resp.completion_text.strip()
                    if any(bad in text for bad in ["不能", "抱歉", "无法", "对不起", "违规", "拒绝", "作为", "不能帮"]):
                        return random.choice(default_msgs)
                    return text
        except Exception as e:
            logger.error(f"【AI模型】生成嘲讽失败: {e}")
        return random.choice(default_msgs)

    async def recall_msg_later(self, bot, message_id, delay):
        if delay <= 0: return
        await asyncio.sleep(delay)
        try:
            await bot.call_action("delete_msg", message_id=message_id)
        except Exception: pass

    async def cleanup_files_later(self, paths, delay=300):
        await asyncio.sleep(max(1, int(delay)))
        for p in paths:
            try:
                os.remove(str(p))
            except Exception:
                pass

    def extract_pools(self, matches):
        evidence = {}
        names_hint = {}
        direct_ids = set()
        first_seen = {}
        titles_by_uid = {}
        status_by_uid = {}
        rt_count = {}
        kemono_links = set()
        
        exclude_sites = ["thefap.net", "kaizty", "misskon.com", "deviantart.com", "thotsbay.com"]
        invalid_ids = {
            "home", "search", "hashtag", "intent", "settings", "i", "share", "login",
            "account", "http", "sotwe", "leaks", "fapello",
        }
        
        def hint_from_title(title, uid):
            m = re.search(r"^\s*(.{1,80}?)\s*\(@" + re.escape(uid) + r"\)", title)
            if m:
                hint = m.group(1).strip()
                if hint:
                    return hint
            return None

        for idx, m in enumerate(matches or []):
            if not isinstance(m, dict): continue
            title = str(m.get("title", ""))
            link = str(m.get("link", ""))
            
            if re.search(r"(?i)\bReplies by\b", title): continue
            if any(site in link.lower() for site in exclude_sites): continue

            current = {}

            def add_id(uid, direct=True, name_hint=None, status_id=None, rt_ref=False):
                if not uid: return
                uid = str(uid).strip().lstrip("@")
                if not uid or len(uid) > 15: return
                if uid.lower() in invalid_ids: return
                if uid not in current:
                    current[uid] = {"direct": bool(direct), "name_hint": name_hint, "status_ids": [], "rt_ref": bool(rt_ref)}
                else:
                    current[uid]["direct"] = current[uid]["direct"] or bool(direct)
                    if not current[uid]["name_hint"] and name_hint:
                        current[uid]["name_hint"] = name_hint
                    current[uid]["rt_ref"] = current[uid]["rt_ref"] or bool(rt_ref)
                if status_id and status_id not in current[uid]["status_ids"]:
                    current[uid]["status_ids"].append(str(status_id))

            is_rt = bool(re.search(r"(?i)\bRT\b|بواسطة|repost|转发", title))
            if is_rt:
                for rid in re.findall(r"(?i)\bRT\s*@([A-Za-z0-9_]{1,15})\b", title):
                    add_id(rid, True, None, rt_ref=True)
            else:
                om = re.search(r"^(.+?)\s+on\s+X", title, re.I)
                on_x_name = None
                if om:
                    raw_name = om.group(1).strip()
                    raw_name = re.sub(r"\(@[^)]+\)", "", raw_name).strip()
                    on_x_name = raw_name
                    eng_name = "".join(re.findall(r'[a-zA-Z0-9_]+', raw_name))
                    if len(eng_name) >= 3: add_id(eng_name, False, raw_name)

                for pm in re.findall(r"\(@([A-Za-z0-9_]{1,15})\)", title):
                    add_id(pm, True, hint_from_title(title, pm))

                if re.search(r"(?i)(?:x\.com|twitter\.com)", link):
                    sm = re.search(r"(?i)(?:x\.com|twitter\.com)/([A-Za-z0-9_]{1,15})/status/(\d+)", link)
                    lm = re.search(r"(?i)(?:x\.com|twitter\.com)/([A-Za-z0-9_]{1,15})", link)
                    if lm:
                        uid = lm.group(1)
                        add_id(
                            uid,
                            True,
                            hint_from_title(title, uid) or on_x_name,
                            sm.group(2) if sm else None,
                        )

                km = re.search(r"https?://(kemono\.[a-z]+)/([a-z0-9]+)/user/(\d+)", link, re.I)
                if km: kemono_links.add(km.groups())

                if any(site in link.lower() for site in ["fapello.com", "fapeza.com", "masterfap.net"]):
                    slash = re.match(r"^([a-zA-Z0-9_]+)\s*/\s*([a-zA-Z0-9_]+)", title)
                    if slash:
                        add_id(slash.group(1).strip(), False, slash.group(1).strip())
                        add_id(slash.group(2).strip(), False, slash.group(2).strip())

            for uid, info in current.items():
                evidence[uid] = evidence.get(uid, 0) + 1
                if uid not in first_seen:
                    first_seen[uid] = idx
                if info["direct"]:
                    direct_ids.add(uid)
                if info.get("rt_ref"):
                    rt_count[uid] = rt_count.get(uid, 0) + 1
                if info["name_hint"] and uid not in names_hint:
                    names_hint[uid] = info["name_hint"]
                if len(titles_by_uid.get(uid, [])) < 5:
                    titles_by_uid.setdefault(uid, []).append(title)
                if info["status_ids"]:
                    statuses = status_by_uid.setdefault(uid, [])
                    for sid in info["status_ids"]:
                        if sid not in statuses and len(statuses) < 3:
                            statuses.append(sid)

        candidates = []
        for uid, score in evidence.items():
            candidates.append({
                "uid": uid,
                "evidence": score,
                "direct": uid in direct_ids,
                "name_hint": names_hint.get(uid),
                "first": first_seen[uid],
                "titles": titles_by_uid.get(uid, []),
                "status_ids": status_by_uid.get(uid, []),
                "rt_count": rt_count.get(uid, 0),
            })
        return candidates, list(kemono_links)

    @staticmethod
    def _parse_json_text(text):
        """兼容直接 JSON 和 Jina Reader 返回的 Markdown 包裹。"""
        text = (text or "").strip()
        try:
            return json.loads(text)
        except Exception:
            start = text.find("{")
            end = text.rfind("}")
            if start != -1 and end > start:
                return json.loads(text[start:end + 1])
            raise

    async def _fx_get_json(self, session, path, timeout_total=None, retries=None, use_jina=None):
        """请求 FxTwitter，带超时、重试、直连回退和 Jina 兜底。"""
        if not path.startswith("/"):
            path = "/" + path
        now = time.time()
        if now < self.fx_down_until:
            raise RuntimeError("FxTwitter 刚才连接失败，正在冷却，请稍后再试")

        total_timeout = max(3, int(timeout_total or self.fx_timeout))
        retry_count = max(1, int(retries or self.fx_retries))
        allow_jina = self.fx_jina_fallback if use_jina is None else bool(use_jina)
        headers = {"User-Agent": self.ua, "Accept": "application/json"}
        timeout = aiohttp.ClientTimeout(
            total=total_timeout,
            connect=min(8, total_timeout),
            sock_read=total_timeout,
        )
        last_err = None
        last_status = 0

        # 1. 复用调用方的会话（沿用原 trust_env 设置），对瞬时连接失败重试
        for base in self.fx_bases:
            for attempt in range(retry_count):
                try:
                    async with session.get(base.rstrip("/") + path, headers=headers, timeout=timeout) as r:
                        last_status = r.status
                        if r.status == 429:
                            last_err = "HTTP 429 触发限流"
                            retry_after = r.headers.get("Retry-After", "")
                            try:
                                wait = float(retry_after) if retry_after else 2.0
                            except Exception:
                                wait = 2.0
                            await asyncio.sleep(max(0.5, min(wait, 5.0)))
                            continue
                        if r.status != 200:
                            last_err = f"HTTP {r.status}"
                            break
                        data = self._parse_json_text(await r.text())
                        if isinstance(data, dict):
                            return data
                        last_err = "返回内容不是 JSON 对象"
                except Exception as e:
                    last_err = f"{type(e).__name__}: {e}"
                    if attempt + 1 < retry_count:
                        await asyncio.sleep(0.8 * (attempt + 1))

        # 该账号不存在时不用再走其它通道
        if last_status == 404:
            raise RuntimeError("HTTP 404")

        # 2. 如果请求被代理环境变量干扰，换一个不读取环境代理的会话再试
        try:
            proxy_free_timeout = aiohttp.ClientTimeout(total=total_timeout, connect=min(8, total_timeout))
            async with aiohttp.ClientSession(trust_env=False) as session2:
                for base in self.fx_bases:
                    try:
                        async with session2.get(base.rstrip("/") + path, headers=headers, timeout=proxy_free_timeout) as r:
                            last_status = r.status
                            if r.status == 200:
                                data = self._parse_json_text(await r.text())
                                if isinstance(data, dict):
                                    return data
                            last_err = f"HTTP {r.status}"
                    except Exception as e:
                        last_err = f"{type(e).__name__}: {e}"
        except Exception as e:
            last_err = f"{type(e).__name__}: {e}"

        # 3. 最后用 Jina Reader 公共代理兜底（可配置关闭）
        if allow_jina:
            try:
                jina_timeout = aiohttp.ClientTimeout(total=max(total_timeout + 8, 20), connect=10)
                async with aiohttp.ClientSession(trust_env=True) as session3:
                    for base in self.fx_bases:
                        target = base.rstrip("/") + path
                        if not target.startswith("http"):
                            target = "https://api.fxtwitter.com" + path
                        try:
                            async with session3.get(
                                "https://r.jina.ai/" + target,
                                headers={"User-Agent": self.ua, "Accept": "text/plain"},
                                timeout=jina_timeout,
                            ) as r:
                                if r.status != 200:
                                    last_err = f"Jina HTTP {r.status}"
                                    continue
                                text = await r.text()
                                marker = "Markdown Content:"
                                idx = text.find(marker)
                                if idx != -1:
                                    text = text[idx + len(marker):]
                                data = self._parse_json_text(text)
                                if isinstance(data, dict):
                                    return data
                        except Exception as e:
                            last_err = f"Jina {type(e).__name__}: {e}"
            except Exception as e:
                last_err = f"Jina {type(e).__name__}: {e}"

        # 网络层面整体失败时短暂熔断，避免一次找鸡挨个账号等超时
        self.fx_down_until = time.time() + 30
        raise RuntimeError(last_err or "FxTwitter 请求失败")

    async def get_fx(self, session, uid):
        if not uid: return "未知", 0
        uid = str(uid).strip().lstrip("@")
        if not uid: return "未知", 0

        cache_key = uid.lower()
        cached = self.fx_cache.get(cache_key)
        if cached and time.time() - cached[2] < 900:
            return cached[0], cached[1]

        try:
            data = await self._fx_get_json(session, f"/{uid}")
            u = data.get("user") or {}
            name = str(u.get("name") or "未知")
            followers = int(u.get("followers") or 0)
            if followers > 0:
                self.fx_cache[cache_key] = (name, followers, time.time())
            return name, followers
        except Exception as e:
            logger.warning(f"查询 X 账号 {uid} 失败: {e}")
            return "未知", 0

    @staticmethod
    def _dhash_bytes(data):
        try:
            im = Image.open(io.BytesIO(data)).convert("L").resize((9, 8), Image.Resampling.LANCZOS)
            px = list(im.getdata())
            bits = 0
            for row in range(8):
                for col in range(8):
                    bits = (bits << 1) | (1 if px[row * 9 + col] > px[row * 9 + col + 1] else 0)
            return bits
        except Exception as e:
            logger.warning(f"图片哈希失败: {e}")
            return None

    @staticmethod
    def _hash_distance(a, b):
        return bin(a ^ b).count("1")

    @staticmethod
    def _thumb_url(url, size="medium"):
        if "name=" in url:
            return re.sub(r"name=[^&]+", f"name={size}", url)
        return url + ("&" if "?" in url else "?") + f"name={size}"

    @staticmethod
    def _extract_hashtags(texts):
        tags = []
        for t in texts or []:
            for tag in re.findall(r"#[^\s#\"'<>]+", str(t)):
                tag = tag.rstrip(".,，。!！?？)]}）】/").lower()
                if len(tag) >= 2 and tag not in tags:
                    tags.append(tag)
        return tags

    async def _fetch_thumb_hash(self, session, url):
        try:
            async with session.get(
                self._thumb_url(url),
                headers={"User-Agent": self.ua},
                timeout=aiohttp.ClientTimeout(total=10, connect=5),
            ) as r:
                if r.status == 200:
                    return self._dhash_bytes(await r.read())
        except Exception as e:
            logger.debug(f"核对图片下载失败: {e}")
        return None

    async def _fetch_user_media(self, session, uid, limit=10):
        try:
            data = await self._fx_get_json(
                session,
                f"/2/profile/{uid}/media",
                timeout_total=10,
                retries=1,
                use_jina=False,
            )
        except Exception as e:
            logger.warning(f"读取 @{uid} 近期媒体失败: {e}")
            return []

        posts = []
        for tw in (data.get("results") or [])[:limit]:
            media = tw.get("media") or {}
            photos = [p.get("url") for p in (media.get("photos") or []) if p.get("url")]
            if not photos:
                continue
            author = tw.get("author") or {}
            posts.append({
                "id": str(tw.get("id") or ""),
                "author": author,
                "uid": str(author.get("screen_name") or ""),
                "name": str(author.get("name") or "未知"),
                "followers": int(author.get("followers") or 0),
                "text": str(tw.get("text") or ""),
                "created": int(tw.get("created_timestamp") or 0),
                "reposted_by": tw.get("reposted_by"),
                "photos": photos,
            })
        return posts

    async def _verify_candidates(self, session, candidates, img_hash):
        """用 X 原帖核对候选：找到同一张图，再用 author/发布时间找原博主。"""
        verified = []
        for c in candidates[: self.verify_candidates]:
            uid = c["uid"]
            tags = self._extract_hashtags(c.get("titles") or [])
            match = None

            # 1. Lens 给了具体推文链接时，直接查推文
            for sid in (c.get("status_ids") or [])[:2]:
                try:
                    data = await self._fx_get_json(
                        session,
                        f"/2/status/{sid}",
                        timeout_total=10,
                        retries=1,
                        use_jina=False,
                    )
                except Exception as e:
                    logger.warning(f"核实推文 {sid} 失败: {e}")
                    continue
                tw = data.get("status") or data.get("tweet") or {}
                if not tw:
                    continue
                author = tw.get("author") or {}
                match = {
                    "uid": str(author.get("screen_name") or uid),
                    "name": str(author.get("name") or c.get("name_hint") or "未知"),
                    "f": int(author.get("followers") or 0),
                    "evidence": c.get("evidence", 0),
                    "direct": True,
                    "first": c.get("first", 0),
                    "source_uid": uid,
                    "created": int(tw.get("created_timestamp") or 0),
                }
                break

            # 2. 没有推文链接时，翻该候选近期的媒体帖，用标题标签+图片哈希核对
            if not match:
                media_posts = await self._fetch_user_media(session, uid, self.verify_media_limit)
                if media_posts:
                    prioritized = []
                    if tags:
                        prioritized = [m for m in media_posts if any(tag in m["text"].lower() for tag in tags)]
                    prioritized_ids = {m["id"] for m in prioritized}
                    ordered = prioritized + [m for m in media_posts if m["id"] not in prioritized_ids]
                    image_checked = False

                    for m in ordered:
                        if img_hash is not None:
                            for url in m["photos"][:4]:
                                h = await self._fetch_thumb_hash(session, url)
                                if h is None:
                                    continue
                                image_checked = True
                                if self._hash_distance(img_hash, h) <= self.verify_hash_threshold:
                                    author = m.get("author") or {}
                                    match = {
                                        "uid": str(author.get("screen_name") or m.get("uid") or uid),
                                        "name": str(author.get("name") or m.get("name") or "未知"),
                                        "f": int(author.get("followers") or m.get("followers") or 0),
                                        "evidence": c.get("evidence", 0),
                                        "direct": True,
                                        "first": c.get("first", 0),
                                        "source_uid": uid,
                                        "created": int(m.get("created") or 0),
                                    }
                                    break
                            if match:
                                break
                        elif tags and any(tag in m["text"].lower() for tag in tags):
                            author = m.get("author") or {}
                            match = {
                                "uid": str(author.get("screen_name") or m.get("uid") or uid),
                                "name": str(author.get("name") or m.get("name") or "未知"),
                                "f": int(author.get("followers") or m.get("followers") or 0),
                                "evidence": c.get("evidence", 0),
                                "direct": True,
                                "first": c.get("first", 0),
                                "source_uid": uid,
                                "created": int(m.get("created") or 0),
                            }
                            break

                    # 图片全部下载失败时，才退回标题标签匹配
                    if not match and not image_checked and tags:
                        for m in ordered:
                            if any(tag in m["text"].lower() for tag in tags):
                                author = m.get("author") or {}
                                match = {
                                    "uid": str(author.get("screen_name") or m.get("uid") or uid),
                                    "name": str(author.get("name") or m.get("name") or "未知"),
                                    "f": int(author.get("followers") or m.get("followers") or 0),
                                    "evidence": c.get("evidence", 0),
                                    "direct": True,
                                    "first": c.get("first", 0),
                                    "source_uid": uid,
                                    "created": int(m.get("created") or 0),
                                }
                                break

            if match:
                verified.append(match)

        # 同一个原博主只保留一条；若同一账号匹配到多条，保留最早发布时间
        by_uid = {}
        for item in verified:
            key = item["uid"].lower()
            old = by_uid.get(key)
            if old is None:
                by_uid[key] = item
                continue
            if item.get("evidence", 0) > old.get("evidence", 0):
                old["evidence"] = item.get("evidence", 0)
            if item.get("created") and (not old.get("created") or item["created"] < old["created"]):
                old["created"] = item["created"]
                old["name"] = item.get("name") or old.get("name")
                old["f"] = item.get("f") or old.get("f")

        result = list(by_uid.values())
        result.sort(key=lambda x: (x.get("created") or 9999999999, -x.get("evidence", 0), x.get("first", 0)))
        return result

    async def _fetch_rss_image_urls(self, session, url, limit=10):
        try:
            async with session.get(
                url,
                headers={
                    "User-Agent": self.ua,
                    "Accept": "application/rss+xml, application/xml, text/xml;q=0.9, */*;q=0.8",
                },
                timeout=aiohttp.ClientTimeout(total=15, connect=6),
            ) as r:
                if r.status != 200:
                    return []
                text = await r.text()
        except Exception as e:
            logger.debug(f"RSS 读取失败 {url}: {e}")
            return []

        urls = []
        for item in re.findall(r"<item\b.*?</item>", text, re.S | re.I):
            images = re.findall(r'<img[^>]+src="([^"]+)"', item, re.I)
            images += re.findall(r'<enclosure[^>]+url="([^"]+)"', item, re.I)
            images += re.findall(r'<media:content[^>]+url="([^"]+)"', item, re.I)
            for u in images:
                u = html.unescape(u)
                if "/profile_images/" in u:
                    continue
                if not any(ext in u.lower() for ext in [".jpg", ".jpeg", ".png", ".webp"]):
                    continue
                if u not in urls:
                    urls.append(u)
            if len(urls) >= limit:
                break
        return urls[:limit]

    async def _get_media_urls(self, session, uid, limit=10):
        def to_large(urls):
            out = []
            for u in urls:
                u = self._thumb_url(u, "large")
                if u not in out:
                    out.append(u)
            return out[:limit]

        try:
            data = await self._fx_get_json(
                session,
                f"/2/profile/{uid}/media",
                timeout_total=8,
                retries=1,
                use_jina=False,
            )
            urls = []
            for tw in (data.get("results") or []):
                for p in ((tw.get("media") or {}).get("photos") or []):
                    u = p.get("url")
                    if u and u not in urls:
                        urls.append(u)
                if len(urls) >= limit:
                    break
            if urls:
                return to_large(urls)
        except Exception as e:
            logger.warning(f"FxTwitter 看图接口失败: {e}")

        urls = await self._fetch_rss_image_urls(session, f"https://fxtwitter.com/{uid}/media.xml", limit)
        if urls:
            return to_large(urls)
        for host in self.nitter_hosts:
            urls = await self._fetch_rss_image_urls(session, f"{host.rstrip('/')}/{uid}/media/rss", limit)
            if urls:
                return to_large(urls)
        return []

    def check_valid_account(self, uid, name, f):
        if f <= 0: return False
        if any(bad in name.lower() for bad in ["account +", "http", "sotwe", "leaks", "fapello", "🔞"]): return False
        return True

    async def resolve_kemono(self, session, k_list):
        accounts = []
        for domain, service, creator_id in k_list[:5]:
            kemono_id = None
            try:
                async with session.get(f"https://{domain}/api/v1/{service}/user/{creator_id}/links", headers={"User-Agent": self.ua, "Accept": "text/css"}, timeout=10) as r:
                    if r.status == 200:
                        data = await r.json(content_type=None)
                        for item in data:
                            if item.get("public_id"): kemono_id = str(item["public_id"]); break
            except: pass
            if not kemono_id:
                try:
                    async with session.get(f"https://{domain}/{service}/user/{creator_id}", headers={"User-Agent": self.ua, "Accept": "text/html"}, timeout=10) as r:
                        if r.status == 200:
                            html = await r.text()
                            m = re.search(r'([a-zA-Z0-9_]+)\.fanbox\.cc', html)
                            if m: kemono_id = m.group(1)
                except: pass
                
            if kemono_id:
                name, f = await self.get_fx(session, kemono_id)
                if self.check_valid_account(kemono_id, name, f):
                    accounts.append({"uid": kemono_id, "name": name, "f": f})
        return accounts

    def _compress_image_sync(self, img_bytes):
        """同步的图片压缩逻辑（仅在大于 480KB 时调用）"""
        MAX_SIZE = 480 * 1024
        try:
            pil_img = Image.open(io.BytesIO(img_bytes))
            if pil_img.mode not in ('RGB', 'L'):
                pil_img = pil_img.convert('RGB')
            
            compressed = False
            for q in [95, 90, 85, 80]:
                output = io.BytesIO()
                pil_img.save(output, format="JPEG", quality=q, optimize=True)
                if output.tell() <= MAX_SIZE:
                    img_bytes = output.getvalue()
                    compressed = True
                    break
            
            if not compressed:
                pil_img.thumbnail((1920, 1920), Image.Resampling.LANCZOS)
                output = io.BytesIO()
                pil_img.save(output, format="JPEG", quality=85, optimize=True)
                img_bytes = output.getvalue()

            return img_bytes
        except Exception as e:
            logger.warning(f"图片压缩异常: {e}")
            return img_bytes

    @filter.regex(r".+")
    async def on_message(self, event: AstrMessageEvent):
        msg = event.message_str.strip()
        group_id = str(getattr(event.message_obj, "group_id", "") or "")
        user_id = event.get_sender_id()
        is_group = bool(group_id and group_id != "0")

        if is_group and self.enable_whitelist and group_id not in self.group_whitelist: return

        if msg in self.look_cmds:
            if not self.enable_look_pic or (is_group and group_id in self.look_pic_blacklist):
                yield event.plain_result(await self.get_smart_roast(event, self.look_pic_msgs, self.prompt_look_disabled))
                return

            raw_msg = event.message_obj.raw_message.get("message", [])
            segs = json.loads(raw_msg) if isinstance(raw_msg, str) else raw_msg
            reply_id = next((x.get("data", {}).get("id") for x in segs if isinstance(x, dict) and x.get("type") == "reply"), None)
            if not reply_id:
                yield event.plain_result(await self.get_smart_roast(event, self.no_reply_msgs, self.prompt_no_reply))
                return
            
            try:
                reply_data = await event.bot.call_action("get_msg", message_id=int(reply_id))
                match = re.search(r"@([A-Za-z0-9_]{1,15})", json.dumps(reply_data, ensure_ascii=False))
                if not match: return
                uid = match.group(1)
                
                auth_key = (group_id, user_id)
                current_time = time.time()
                
                for k in list(self.look_pic_auth.keys()):
                    if current_time - self.look_pic_auth[k]["time"] > self.look_pic_timeout + 3600:
                        del self.look_pic_auth[k]

                record = self.look_pic_auth.get(auth_key)

                if record:
                    if record["uid"] != uid:
                        yield event.plain_result("❌ 这与你刚才查询的账号不符，请引用正确的消息。")
                        return
                    if record.get("viewed"):
                        yield event.plain_result(await self.get_smart_roast(event, self.already_used_msgs, self.prompt_used))
                        return
                    if record.get("busy"):
                        yield event.plain_result("⏳ 正在提取图片，请稍候...")
                        return
                    if current_time - record["time"] > self.look_pic_timeout:
                        yield event.plain_result(await self.get_smart_roast(event, self.expired_msgs, self.prompt_expired))
                        return

                    record["busy"] = True
                else:
                    is_others = False
                    for k, v in self.look_pic_auth.items():
                        if v["uid"] == uid and k[0] == group_id:
                            is_others = True
                            break
                    if is_others:
                        yield event.plain_result(await self.get_smart_roast(event, self.no_auth_msgs, self.prompt_borrow))
                    else:
                        yield event.plain_result(await self.get_smart_roast(event, self.already_used_msgs, self.prompt_used))
                    return

                sent_ok = False
                try:
                    yield event.plain_result("🔍 正在提取图片...")
                    async with aiohttp.ClientSession(trust_env=True) as session:
                        try:
                            img_urls = await self._get_media_urls(session, uid, 10)
                        except Exception as e:
                            logger.error(f"看图获取媒体失败: {e}")
                            yield event.plain_result("❌ 获取图片列表失败，请稍后重试。")
                            return

                        if not img_urls:
                            yield event.plain_result("❌ 该账号近期没有图片")
                            return

                        async def fetch_img(u):
                            try:
                                async with session.get(
                                    u,
                                    headers={"User-Agent": self.ua},
                                    timeout=aiohttp.ClientTimeout(total=20, connect=8),
                                ) as ir:
                                    if ir.status == 200:
                                        return await ir.read()
                            except Exception as e:
                                logger.warning(f"看图图片下载失败: {e}")
                            return None

                        async def process_img(u, b):
                            if not b:
                                return None
                            ext = ".jpg"
                            low = u.split("?")[0].lower()
                            for e in (".jpeg", ".jpg", ".png", ".webp", ".gif"):
                                if low.endswith(e):
                                    ext = ".jpg" if e == ".jpeg" else e
                                    break
                            if len(b) > 2 * 1024 * 1024:
                                b = await asyncio.to_thread(self._compress_image_sync, b)
                                ext = ".jpg"
                            return b, ext

                        downloaded = await asyncio.gather(*(fetch_img(u) for u in img_urls))
                        items = []
                        for u, b in zip(img_urls, downloaded):
                            item = await process_img(u, b)
                            if item:
                                items.append(item)
                        if not items:
                            yield event.plain_result("❌ 图片下载失败，请稍后重试。")
                            return

                        try:
                            info = await event.bot.call_action("get_login_info")
                            bot_qq = int(info.get("user_id", 10000))
                            bot_name = info.get("nickname", "小祥")
                        except Exception:
                            bot_qq = getattr(event.message_obj, "self_id", 10000)
                            bot_name = "小祥"

                        # 优先用本地文件发送，避免大 base64 撑爆 NapCat；失败再退回 base64
                        look_files = []
                        for b, ext in items:
                            f = CACHE_DIR / f"look_{uuid.uuid4().hex}{ext}"
                            f.write_bytes(b)
                            look_files.append(f)
                        asyncio.create_task(self.cleanup_files_later(look_files, 300))

                        def make_nodes(file_values):
                            nodes = [{"type": "node", "data": {"user_id": bot_qq, "nickname": bot_name, "content": [{"type": "image", "data": {"file": v}}]}} for v in file_values]
                            nodes.append({"type": "node", "data": {"user_id": bot_qq, "nickname": bot_name, "content": [{"type": "text", "data": {"text": "⚠️ 提示：请自行核对是否为本人。"}}]}})
                            return nodes

                        async def send_nodes(nodes):
                            if is_group:
                                return await event.bot.call_action("send_group_forward_msg", group_id=int(group_id), messages=nodes)
                            return await event.bot.call_action("send_private_forward_msg", user_id=int(user_id), messages=nodes)

                        ret = None
                        try:
                            ret = await send_nodes(make_nodes([f"file://{f.resolve()}" for f in look_files]))
                        except Exception as e:
                            logger.warning(f"看图 file:// 发送失败，改用 base64 重试: {e}")
                            b64_chunks = []
                            for b, _ in items:
                                b64_chunks.append(await asyncio.to_thread(self._compress_image_sync, b))
                            b64_list = [f"base64://{base64.b64encode(b).decode('utf-8')}" for b in b64_chunks]
                            ret = await send_nodes(make_nodes(b64_list))
                        sent_ok = True
                        if self.auto_recall_time > 0 and isinstance(ret, dict) and ret.get("message_id"):
                            asyncio.create_task(self.recall_msg_later(event.bot, int(ret["message_id"]), self.auto_recall_time))
                except Exception as e:
                    logger.error(f"看图错误: {e}")
                    yield event.plain_result("❌ 看图失败，请稍后重试。")
                finally:
                    record["busy"] = False
                    if sent_ok:
                        record["viewed"] = True
            except Exception as e:
                logger.error(f"看图错误: {e}")
                yield event.plain_result("❌ 看图失败，请稍后重试。")
            return

        if msg not in self.commands: return
        if is_group and group_id in self.disabled_groups:
            yield event.plain_result(await self.get_smart_roast(event, self.disabled_msgs, self.prompt_group_disabled))
            return

        now_time = time.time()
        if is_group:
            last_time = self.search_cooldown.get(group_id, 0)
            if now_time - last_time < self.search_cooldown_time:
                yield event.plain_result(await self.get_smart_roast(event, ["急什么？赶着投胎吗？"], self.prompt_cooldown))
                return
            self.search_cooldown[group_id] = now_time

        if not self.api_key:
            yield event.plain_result("❌ 未配置 SerpApi API Key。")
            return
        
        raw_msg = event.message_obj.raw_message.get("message", [])
        segs = json.loads(raw_msg) if isinstance(raw_msg, str) else raw_msg
        reply_id = next((x.get("data", {}).get("id") for x in segs if isinstance(x, dict) and x.get("type") == "reply"), None)
        if not reply_id:
            yield event.plain_result(await self.get_smart_roast(event, self.no_reply_msgs, self.prompt_no_reply))
            return
        
        yield event.plain_result("🔍 正在查询...")
        
        try:
            msg_data = await event.bot.call_action("get_msg", message_id=int(reply_id))
            url = None
            def walk(o):
                nonlocal url
                if isinstance(o, dict):
                    if o.get("type") == "image": url = o.get("data", {}).get("url")
                    for v in o.values(): walk(v)
                elif isinstance(o, list):
                    for i in o: walk(i)
            walk(msg_data)
            if not url: return

            async with aiohttp.ClientSession(trust_env=True) as session:
                try:
                    async with session.get(url, headers={"User-Agent": self.ua}, timeout=15) as r:
                        img_bytes = await r.read()
                except Exception as e:
                    yield event.plain_result(f"❌ 下载图片失败: {e}")
                    return

                img_hash = self._dhash_bytes(img_bytes)

                MAX_SIZE = 480 * 1024
                if len(img_bytes) > MAX_SIZE:
                    # 🚨 使用 to_thread 后台多线程压缩，防卡死
                    img_bytes = await asyncio.to_thread(self._compress_image_sync, img_bytes)
                    logger.info(f"【小祥】图片过大，已后台压缩至 {len(img_bytes) // 1024}KB")

                form = aiohttp.FormData()
                form.add_field("api_key", self.api_key)
                form.add_field("image", img_bytes, filename="img.jpg", content_type="image/jpeg")
                try:
                    async with session.post("https://serpapi.com/image", data=form, timeout=30) as r:
                        resp_data = await r.json()
                        img_id = resp_data.get("image_id")
                        if not img_id: 
                            yield event.plain_result(f"❌ 识图失败，API返回: {resp_data}")
                            return
                except Exception as e:
                    yield event.plain_result(f"❌ 连接 SerpApi 失败: {e}")
                    return

                base_params = {"engine": "google_lens", "api_key": self.api_key, "image_id": img_id, "hl": self.hl, "country": self.country, "safe": self.safe, "auto_crop": "false"}
                unconfirmed = []
                
                async def process_step(m_type):
                    try:
                        async with session.get("https://serpapi.com/search", params={**base_params, "type": m_type}, timeout=20) as r:
                            data = await r.json(content_type=None)
                            candidates, k_links = self.extract_pools(data.get(m_type, []) or [])
                    except Exception as e:
                        logger.error(f"SerpApi {m_type} 获取失败: {e}")
                        return []

                    if candidates:
                        candidates.sort(key=lambda x: (-x["evidence"], 0 if x["direct"] else 1, x["first"]))
                        logger.info(
                            f"【找鸡候选】{m_type}: " +
                            ", ".join(f"@{c['uid']}×{c['evidence']}{'*' if c['direct'] else ''}" for c in candidates[:12])
                        )

                    accs = []
                    
                    for c in candidates[:15]:
                        uid = c["uid"]
                        try:
                            name, f = await self.get_fx(session, uid)
                        except Exception:
                            name, f = "未知", 0
                        lookup_ok = (name != "未知") or f > 0

                        if lookup_ok:
                            if self.check_valid_account(uid, name, f):
                                accs.append({
                                    "uid": uid,
                                    "name": name,
                                    "f": f,
                                    "evidence": c["evidence"],
                                    "direct": c["direct"],
                                    "first": c["first"],
                                    "rt_count": c.get("rt_count", 0),
                                })
                        elif c["direct"]:
                            fallback_name = c.get("name_hint") or name
                            if any(bad in fallback_name.lower() for bad in ["account +", "http", "sotwe", "leaks", "fapello", "🔞"]):
                                continue
                            accs.append({
                                "uid": uid,
                                "name": fallback_name,
                                "f": f if f > 0 else 0,
                                "evidence": c["evidence"],
                                "direct": True,
                                "first": c["first"],
                                "rt_count": c.get("rt_count", 0),
                            })
                    
                    if accs:
                        accs.sort(key=lambda x: (-x["evidence"], -x["f"], 0 if x["direct"] else 1, x["first"]))
                        verified = await self._verify_candidates(session, accs, img_hash)
                        if verified:
                            return verified
                        if len(accs) == 1:
                            return accs

                        # 原帖日期较老时，近期媒体里找不到原图；
                        # 如果 Lens 多个结果都明确写着 "RT @某人"，这个 @ 就是原推作者。
                        rt_sources = [x for x in accs if x.get("rt_count", 0) > 0]
                        if rt_sources:
                            rt_sources.sort(key=lambda x: (-x.get("rt_count", 0), -x.get("evidence", 0), -x.get("f", 0), x.get("first", 0)))
                            top_rt = rt_sources[0]
                            second_rt = rt_sources[1].get("rt_count", 0) if len(rt_sources) > 1 else 0
                            if top_rt.get("rt_count", 0) > second_rt:
                                logger.info(
                                    f"【找鸡核对】近期媒体未找到原图，但多个 RT 结果指向 @{top_rt['uid']}，按原博主处理"
                                )
                                return [top_rt]

                        for item in accs:
                            if all(item["uid"].lower() != old["uid"].lower() for old in unconfirmed):
                                unconfirmed.append(item)
                        return []
                            
                    if k_links:
                        k_accs = await self.resolve_kemono(session, k_links)
                        if k_accs: return k_accs
                            
                    return accs

                all_valid_accounts = await process_step("exact_matches")
                if not all_valid_accounts:
                    all_valid_accounts = await process_step("visual_matches")

                if all_valid_accounts:
                    best_acc = all_valid_accounts[0]
                    clean_name = re.sub(r'https?://\S+', '', best_acc['name'])
                    clean_name = re.sub(r'(?i)account\s*\+?', '', clean_name)
                    clean_name = clean_name.replace('|', ' ').replace('✨', '').strip()
                    clean_name = re.sub(r'\s+', ' ', clean_name)
                    
                    reply_msg = f"🎯 **查询结果**\n🌐 平台：X\n👤 名字：{clean_name}\n🆔 账号：@{best_acc['uid']}\n🔗 主页：https://x.com/{best_acc['uid']}\n"
                    if self.enable_look_pic:
                        self.look_pic_auth[(group_id, user_id)] = {"uid": best_acc['uid'], "time": time.time(), "viewed": False}
                        reply_msg += f"\n💡 提示：回复「{self.look_cmds[0]}」并引用本条消息，可获取图片。"
                    reply_msg += "\n⚠️ 识图存在误差，请自行核对哦~"
                    yield event.plain_result(reply_msg)
                else:
                    if unconfirmed:
                        candidates = unconfirmed[:5]
                        cand_text = "、".join(f"@{x['uid']}" for x in candidates)
                        yield event.plain_result(
                            f"❌ 未能确认原博主，候选：{cand_text}\n"
                            f"请换个清晰图再试，或手动核对。"
                        )
                    else:
                        yield event.plain_result("❌ 未能找到有效账号")
        except Exception as e: 
            logger.error(f"终极报错: {e}")
            yield event.plain_result(f"❌ 处理异常: {e}")

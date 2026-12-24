"""Model transports and explicit workspace grants. No prompting or interpretation."""

import http.client
import json
import os
from urllib.parse import urlsplit

from ..agent import dsh
from ..ontology import require
from .store import encode


def permitted_release(agent, version):
    """Only exact, administratively listed published Agent versions; no broad wildcard."""
    selected = {
        v.strip() for v in os.getenv("KOWIKI_DSH_RELEASES", "").split(",") if v.strip()
    }
    return bool(agent and version and f"{agent}@{version}" in selected)


def team_runs_enabled(team):
    teams = {v.strip() for v in os.getenv("KOWIKI_AGENT_RUN_TEAMS", "").split(",") if v.strip()}
    return team in teams and dsh.configured() and dsh.available()


def release_allowed(team, agent, version):
    """A released version can open a new conversation only with an explicit grant."""
    return bool(team_runs_enabled(team) or (
        permitted_release(agent, version) and dsh.configured() and dsh.available()
    ))


def builder_allowed(team):
    teams = {
        x.strip()
        for x in os.getenv("KOWIKI_BUILDER_MODEL_TEAMS", "").split(",")
        if x.strip()
    }
    return bool(team in teams and available())


def trial_allowed(team):
    """Building a draft never authorizes it for use in a project."""
    allowed = {
        v.strip()
        for v in os.getenv("KOWIKI_AGENT_TRIAL_TEAMS", "").split(",")
        if v.strip()
    }
    return bool(team in allowed and dsh.configured() and dsh.available())


def available(s=None):
    if s and s.get("agentRun") and not dsh.configured():
        return False
    if dsh.configured():
        if s is not None:
            permitted = {
                p.strip()
                for p in os.getenv("KOWIKI_DSH_PROJECTS", "").split(",")
                if p.strip()
            }
            pin = s.get("selection", {})
            if pin.get("runtime"):
                from ..agent.definition import FORMAT

                if pin.get("trialRev"):
                    return bool(
                        s["demo"]
                        and pin["runtime"] == FORMAT
                        and not pin.get("releaseHash")
                        and pin.get("trialOntology")
                        and pin.get("agentDigest")
                        and s.get("trialDefinition")
                        and trial_allowed(pin.get("team"))
                    )
                # An explicit host opt-in for new versions. Building a draft never authorizes chat.
                return bool(
                    pin["runtime"] == FORMAT
                    and not s["demo"]
                    and dsh.available()
                    and pin.get("releaseHash")
                    and pin.get("ontology")
                    and pin.get("agentDigest")
                    and (
                        release_allowed(pin.get("team"), pin.get("agent"), pin.get("version"))
                        or s["id"] in permitted
                    )
                )
            by_release = (
                pin.get("releaseHash")
                and pin.get("ontology")
                and permitted_release(pin.get("agent"), pin.get("version"))
            )
            if s["demo"] or (s["id"] not in permitted and not by_release):
                return False
        return dsh.available()
    return not os.getenv("KOWIKI_MODEL_PROVIDER") and bool(
        os.getenv("KOWIKI_MODEL_URL") and os.getenv("KOWIKI_MODEL")
    )


def model_name():
    return dsh.MODEL if dsh.configured() else os.getenv("KOWIKI_MODEL")


def prefer_dsh():
    """UI preference only. Check team and project authorization independently."""
    return dsh.configured() and os.getenv("KOWIKI_DSH_DEFAULT") == "1"


def http_text(system, project, message):
    url = urlsplit(os.environ["KOWIKI_MODEL_URL"])
    require(
        url.hostname
        and not url.username
        and not url.password
        and (
            url.scheme == "https"
            or (
                url.scheme == "http"
                and url.hostname in ("localhost", "127.0.0.1", "::1")
            )
        ),
        "模型地址需要 HTTPS 或本机测试接口",
    )
    payload = encode(
        {
            "model": os.environ["KOWIKI_MODEL"],
            "messages": [
                {"role": "system", "content": system},
                {
                    "role": "user",
                    "content": encode({"project": project, "request": message}),
                },
            ],
            "stream": False,
        }
    ).encode()
    require(len(payload) <= 512000, "上下文超过模型传输上限，请精简当前工作稿")
    headers = {"Content-Type": "application/json"}
    if os.getenv("KOWIKI_MODEL_KEY"):
        headers["Authorization"] = "Bearer " + os.environ["KOWIKI_MODEL_KEY"]
    Client = (
        http.client.HTTPSConnection
        if url.scheme == "https"
        else http.client.HTTPConnection
    )
    conn = Client(url.hostname, url.port, timeout=65)
    try:
        conn.request("POST", url.path or "/", payload, headers)
        resp = conn.getresponse()
        require(resp.status == 200, f"模型返回 {resp.status}，可切回本地模式继续")
        body = resp.read(512002)
        require(len(body) < 512002, "模型响应过长")
        text = json.loads(body)["choices"][0]["message"]["content"].strip()
        return text
    except (
        KeyError,
        TypeError,
        IndexError,
        AttributeError,
        json.JSONDecodeError,
        OSError,
        http.client.HTTPException,
    ) as exc:
        raise ValueError(
            "模型响应不可用。未修改项目，请检查配置或切回本地模式。"
        ) from exc
    finally:
        conn.close()

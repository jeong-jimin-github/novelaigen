"""
NovelAI 이미지 자동 생성 스크립트.

JSON 설정에서 공통 프롬프트와 이미지별 프롬프트를 조합해 이미지를 일괄 생성합니다.
인증은 NovelAI Persistent API Token을 우선 사용하고, 기존 이메일/비밀번호
로그인 방식도 호환용으로 지원합니다.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import sys
import time
import zipfile
from base64 import urlsafe_b64encode
from hashlib import blake2b
from pathlib import Path
from typing import Any

try:
    import requests
except ImportError:
    print("requests 패키지가 필요합니다: pip install requests")
    sys.exit(1)

try:
    from dotenv import load_dotenv
except ImportError:
    print("python-dotenv 패키지가 필요합니다: pip install python-dotenv")
    sys.exit(1)


LOGIN_URL = "https://api.novelai.net/user/login"
GENERATE_URL = "https://image.novelai.net/ai/generate-image"

DEFAULT_MODEL = "nai-diffusion-4-5-full"

DEFAULT_PARAMS: dict[str, Any] = {
    "width": 832,
    "height": 1216,
    "steps": 28,
    "scale": 6.0,
    "sampler": "k_euler_ancestral",
    "n_samples": 1,
    "ucPreset": 0,
    "qualityToggle": True,
    "autoSmea": True,
    "dynamic_thresholding": False,
    "seed": 0,  # 0 = 랜덤
    "negative_prompt": (
        "lowres, {bad}, error, fewer, extra, missing, worst quality, jpeg artifacts, "
        "bad quality, watermark, unfinished, displeasing, chromatic aberration, "
        "signature, extra digits, artistic error, username, scan, [abstract]"
    ),
}

OVERRIDABLE_PARAMS = (
    "width",
    "height",
    "steps",
    "scale",
    "sampler",
    "seed",
    "negative_prompt",
    "qualityToggle",
    "autoSmea",
)

TOKEN_ENV_NAMES = (
    "NAI_API_KEY",
    "NAI_API_TOKEN",
    "NOVELAI_API_KEY",
    "NOVELAI_API_TOKEN",
)


def _argon_hash(email: str, password: str, size: int, domain: str) -> str:
    try:
        import argon2
    except ImportError as exc:
        raise RuntimeError(
            "이메일/비밀번호 로그인에는 argon2-cffi가 필요합니다: "
            "pip install argon2-cffi"
        ) from exc

    pre_salt = f"{password[:6]}{email}{domain}"
    blake = blake2b(digest_size=16)
    blake.update(pre_salt.encode())
    salt = blake.digest()
    raw = argon2.low_level.hash_secret_raw(
        password.encode(),
        salt,
        2,
        int(2000000 / 1024),
        1,
        size,
        argon2.low_level.Type.ID,
    )
    return urlsafe_b64encode(raw).decode()


def login(email: str, password: str) -> str:
    """이메일/비밀번호로 로그인하여 세션 access token을 반환합니다."""
    access_key = _argon_hash(email, password, 64, "novelai_data_access_key")[:64]
    resp = requests.post(LOGIN_URL, json={"key": access_key}, timeout=30)
    if resp.status_code != 201:
        raise RuntimeError(f"로그인 실패 (HTTP {resp.status_code}): {resp.text}")
    token = resp.json().get("accessToken")
    if not token:
        raise RuntimeError("accessToken을 받지 못했습니다.")
    return token


def get_auth_token() -> tuple[str, str]:
    """환경변수에서 인증 정보를 읽고 (token, 설명)을 반환합니다.

    Persistent API Token이 있으면 이메일/비밀번호보다 우선합니다.
    """
    for env_name in TOKEN_ENV_NAMES:
        token = os.getenv(env_name, "").strip()
        if token:
            return token, f"Persistent API Token ({env_name})"

    email = os.getenv("NAI_EMAIL", "").strip()
    password = os.getenv("NAI_PASSWORD", "").strip()
    if email and password:
        return login(email, password), f"이메일 로그인 ({email})"

    token_names = ", ".join(TOKEN_ENV_NAMES)
    raise RuntimeError(
        "인증 정보가 없습니다. .env에 Persistent API Token "
        f"({token_names} 중 하나)을 설정하거나 NAI_EMAIL/NAI_PASSWORD를 설정해주세요."
    )


def _join_prompts(*parts: Any) -> str:
    """빈 프롬프트를 제외하고 쉼표 한 칸으로 안전하게 결합합니다."""
    normalized: list[str] = []
    for part in parts:
        if part is None:
            continue
        text = str(part).strip().strip(",").strip()
        if text:
            normalized.append(text)
    return ", ".join(normalized)


def load_json(path: str | Path) -> list[dict[str, Any]]:
    """신규/레거시 JSON을 읽어 이미지별 완성 설정 목록으로 변환합니다.

    신규 형식:
      {
        "common_prompt": "...",
        "common_negative_prompt": "...",
        "defaults": {...},
        "images": [{"filename": "...", "prompt": "..."}]
      }

    기존의 단일 객체 또는 배열 형식도 계속 지원합니다.
    """
    with open(path, encoding="utf-8") as f:
        data = json.load(f)

    if isinstance(data, dict) and "images" in data:
        images = data["images"]
        if not isinstance(images, list):
            raise ValueError("'images'는 배열이어야 합니다.")

        defaults = data.get("defaults", {})
        if defaults is None:
            defaults = {}
        if not isinstance(defaults, dict):
            raise ValueError("'defaults'는 객체여야 합니다.")

        common_prompt = data.get("common_prompt", "")
        common_negative = data.get("common_negative_prompt", "")

        entries: list[dict[str, Any]] = []
        for index, image in enumerate(images, 1):
            if not isinstance(image, dict):
                raise ValueError(f"images[{index - 1}]는 객체여야 합니다.")
            entry = {**defaults, **image}
            entry["prompt"] = _join_prompts(common_prompt, image.get("prompt", ""))

            default_negative = defaults.get("negative_prompt", "")
            image_negative = image.get("negative_prompt", "")
            if common_negative or default_negative or "negative_prompt" in image:
                entry["negative_prompt"] = _join_prompts(
                    common_negative, default_negative, image_negative
                )
            entries.append(entry)
        return entries

    if isinstance(data, dict):
        return [data]
    if isinstance(data, list):
        if not all(isinstance(item, dict) for item in data):
            raise ValueError("JSON 배열의 각 항목은 객체여야 합니다.")
        return data
    raise ValueError("JSON은 설정 객체 또는 이미지 객체 배열이어야 합니다.")


def build_payload(entry: dict[str, Any]) -> dict[str, Any]:
    """이미지 설정 한 항목을 NovelAI API 페이로드로 변환합니다."""
    params = {**DEFAULT_PARAMS}

    for key in OVERRIDABLE_PARAMS:
        if key in entry:
            params[key] = entry[key]

    prompt = str(entry.get("prompt", "")).strip()
    if not prompt:
        raise ValueError("prompt가 비어 있습니다.")
    model = entry.get("model", DEFAULT_MODEL)

    params["v4_prompt"] = {
        "caption": {
            "base_caption": prompt,
            "char_captions": [],
        },
        "use_coords": False,
        "use_order": True,
    }
    params["v4_negative_prompt"] = {
        "caption": {
            "base_caption": params["negative_prompt"],
            "char_captions": [],
        },
        "use_coords": False,
        "use_order": True,
    }

    return {
        "input": prompt,
        "model": model,
        "action": "generate",
        "parameters": params,
    }


def generate_image(token: str, payload: dict[str, Any]) -> bytes:
    """이미지 생성 요청을 보내고 첫 번째 PNG bytes를 반환합니다."""
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "application/x-zip-compressed, */*",
    }
    resp = requests.post(GENERATE_URL, json=payload, headers=headers, timeout=120)
    if resp.status_code != 200:
        raise RuntimeError(f"생성 실패 (HTTP {resp.status_code}): {resp.text[:300]}")

    try:
        with zipfile.ZipFile(io.BytesIO(resp.content)) as z:
            names = [name for name in z.namelist() if not name.endswith("/")]
            if not names:
                raise RuntimeError("ZIP에 파일이 없습니다.")
            return z.read(names[0])
    except zipfile.BadZipFile as exc:
        raise RuntimeError("NovelAI 응답이 유효한 ZIP 파일이 아닙니다.") from exc


def sanitize_filename(name: Any) -> str:
    value = str(name)
    for ch in r'\/:*?"<>|':
        value = value.replace(ch, "_")
    return value.strip().strip(".")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="JSON 프롬프트 목록으로 NovelAI 이미지를 일괄 생성합니다."
    )
    parser.add_argument("json_file", help="프롬프트 JSON 파일")
    parser.add_argument(
        "output_dir",
        nargs="?",
        default="output",
        help="출력 폴더 (기본값: output)",
    )
    return parser.parse_args(argv)


def main() -> int:
    args = parse_args()
    output_dir = Path(args.output_dir)

    try:
        entries = load_json(args.json_file)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"JSON 로드 실패: {exc}")
        return 1

    if not entries:
        print("JSON에 생성할 이미지가 없습니다.")
        return 1

    output_dir.mkdir(parents=True, exist_ok=True)
    print(f"JSON 로드 완료: {len(entries)}개 항목")

    load_dotenv()
    try:
        token, auth_description = get_auth_token()
    except RuntimeError as exc:
        print(f"오류: {exc}")
        return 1
    print(f"인증 완료: {auth_description}")

    print(f"\n출력 폴더: {output_dir.resolve()}")
    print("─" * 40)

    success = fail = 0
    for i, entry in enumerate(entries, 1):
        filename = sanitize_filename(entry.get("filename", f"image_{i:04d}"))
        if not filename:
            filename = f"image_{i:04d}"
        out_path = output_dir / f"{filename}.png"

        print(f"[{i}/{len(entries)}] {filename}.png 생성 중...", end=" ", flush=True)
        try:
            payload = build_payload(entry)
            png_bytes = generate_image(token, payload)
            out_path.write_bytes(png_bytes)
            print(f"저장됨 ({len(png_bytes) // 1024} KB)")
            success += 1
        except Exception as exc:
            print(f"실패 → {exc}")
            fail += 1

        if i < len(entries):
            time.sleep(1.5)

    print("─" * 40)
    print(f"완료: 성공 {success}개 / 실패 {fail}개")
    return 0 if fail == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())

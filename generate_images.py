"""
NovelAI 이미지 자동 생성 스크립트
JSON 파일에서 프롬프트와 파일명을 읽어 이미지를 생성합니다.
로그인 방식 인증 (이메일 + 비밀번호)
"""

import json
import os
import sys
import zipfile
import io
import time
from hashlib import blake2b
from base64 import urlsafe_b64encode
from pathlib import Path

try:
    import requests
except ImportError:
    print("requests 패키지가 필요합니다: pip install requests")
    sys.exit(1)

try:
    import argon2
except ImportError:
    print("argon2-cffi 패키지가 필요합니다: pip install argon2-cffi")
    sys.exit(1)

try:
    from dotenv import load_dotenv
except ImportError:
    print("python-dotenv 패키지가 필요합니다: pip install python-dotenv")
    sys.exit(1)


# ── 상수 ──────────────────────────────────────────────────────────────────────
LOGIN_URL    = "https://api.novelai.net/user/login"
GENERATE_URL = "https://image.novelai.net/ai/generate-image"

DEFAULT_MODEL = "nai-diffusion-4-5-full"

DEFAULT_PARAMS = {
    "width":            832,
    "height":           1216,
    "steps":            28,
    "scale":            6.0,
    "sampler":          "k_euler_ancestral",
    "n_samples":        1,
    "ucPreset":         0,
    "qualityToggle":    True,
    "autoSmea":         True,
    "dynamic_thresholding": False,
    "seed":             0,          # 0 = 랜덤
    "negative_prompt":  "lowres, {bad}, error, fewer, extra, missing, worst quality, jpeg artifacts, bad quality, watermark, unfinished, displeasing, chromatic aberration, signature, extra digits, artistic error, username, scan, [abstract]",
}


# ── 인증 ──────────────────────────────────────────────────────────────────────
def _argon_hash(email: str, password: str, size: int, domain: str) -> str:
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
    """이메일/비밀번호로 로그인하여 access token 반환"""
    access_key = _argon_hash(email, password, 64, "novelai_data_access_key")[:64]
    resp = requests.post(LOGIN_URL, json={"key": access_key}, timeout=30)
    if resp.status_code != 201:
        raise RuntimeError(f"로그인 실패 (HTTP {resp.status_code}): {resp.text}")
    token = resp.json().get("accessToken")
    if not token:
        raise RuntimeError("accessToken을 받지 못했습니다.")
    return token


# ── 이미지 생성 ───────────────────────────────────────────────────────────────
def build_payload(entry: dict) -> dict:
    """JSON 항목 하나를 API 페이로드로 변환"""
    params = {**DEFAULT_PARAMS}

    # 항목별 오버라이드 허용
    for key in ("width", "height", "steps", "scale", "sampler", "seed",
                "negative_prompt", "qualityToggle", "autoSmea"):
        if key in entry:
            params[key] = entry[key]

    prompt = entry.get("prompt", "")
    model  = entry.get("model", DEFAULT_MODEL)

    # V4 구조 프롬프트
    params["v4_prompt"] = {
        "caption": {
            "base_caption": prompt,
            "char_captions": [],
        },
        "use_coords":     False,
        "use_order":      True,
    }
    params["v4_negative_prompt"] = {
        "caption": {
            "base_caption": params["negative_prompt"],
            "char_captions": [],
        },
        "use_coords": False,
        "use_order":  True,
    }

    return {
        "input":      prompt,
        "model":      model,
        "action":     "generate",
        "parameters": params,
    }


def generate_image(token: str, payload: dict) -> bytes:
    """이미지 생성 요청 → PNG bytes 반환"""
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type":  "application/json",
        "Accept":        "application/x-zip-compressed, */*",
    }
    resp = requests.post(GENERATE_URL, json=payload, headers=headers, timeout=120)
    if resp.status_code != 200:
        raise RuntimeError(f"생성 실패 (HTTP {resp.status_code}): {resp.text[:300]}")

    # 응답은 zip 파일 → 첫 번째 PNG 추출
    with zipfile.ZipFile(io.BytesIO(resp.content)) as z:
        names = z.namelist()
        if not names:
            raise RuntimeError("ZIP에 파일이 없습니다.")
        return z.read(names[0])


# ── 메인 ──────────────────────────────────────────────────────────────────────
def load_json(path: str) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, dict):
        data = [data]
    if not isinstance(data, list):
        raise ValueError("JSON은 객체 또는 배열이어야 합니다.")
    return data


def sanitize_filename(name: str) -> str:
    for ch in r'\/:*?"<>|':
        name = name.replace(ch, "_")
    return name.strip()


def main():
    # ── 인자 처리 ──
    if len(sys.argv) < 2:
        print("사용법: python generate_images.py <json파일> [출력폴더]")
        print()
        print("JSON 형식 예시:")
        print(json.dumps([
            {
                "filename": "example_01",
                "prompt":   "1girl, white dress, flower garden, best quality",
                "negative_prompt": "worst quality, lowres",
                "width":    832,
                "height":   1216,
            }
        ], ensure_ascii=False, indent=2))
        sys.exit(1)

    json_path   = sys.argv[1]
    output_dir  = Path(sys.argv[2]) if len(sys.argv) >= 3 else Path("output")
    output_dir.mkdir(parents=True, exist_ok=True)

    entries = load_json(json_path)
    print(f"JSON 로드 완료: {len(entries)}개 항목")

    # ── 로그인 ──
    load_dotenv()
    email    = os.getenv("NAI_EMAIL", "").strip()
    password = os.getenv("NAI_PASSWORD", "").strip()

    if not email or not password:
        print("오류: .env 파일에 NAI_EMAIL과 NAI_PASSWORD를 설정해주세요.")
        sys.exit(1)

    print(f"\n로그인 중... ({email})", end=" ", flush=True)
    token = login(email, password)
    print("완료")

    # ── 생성 루프 ──
    print(f"\n출력 폴더: {output_dir.resolve()}")
    print("─" * 40)

    success = fail = 0
    for i, entry in enumerate(entries, 1):
        filename = sanitize_filename(entry.get("filename", f"image_{i:04d}"))
        out_path = output_dir / f"{filename}.png"

        print(f"[{i}/{len(entries)}] {filename}.png 생성 중...", end=" ", flush=True)
        try:
            payload   = build_payload(entry)
            png_bytes = generate_image(token, payload)
            out_path.write_bytes(png_bytes)
            print(f"저장됨 ({len(png_bytes)//1024} KB)")
            success += 1
        except Exception as e:
            print(f"실패 → {e}")
            fail += 1

        # 연속 요청 간 짧은 대기 (서버 부하 방지)
        if i < len(entries):
            time.sleep(1.5)

    print("─" * 40)
    print(f"완료: 성공 {success}개 / 실패 {fail}개")


if __name__ == "__main__":
    main()

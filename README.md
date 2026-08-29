# novelaigen

JSON 파일에 프롬프트를 작성하면 NovelAI Image Generation API로 이미지를 일괄 생성해 저장하는 Python 도구입니다.

공통 품질 태그, 작화/작가 태그, 공통 네거티브 프롬프트는 JSON에 **한 번만** 작성하고 각 이미지에는 서로 다른 내용만 적을 수 있습니다. 인증은 NovelAI의 **Persistent API Token** 사용을 권장하며, 기존 이메일/비밀번호 로그인도 지원합니다.

## 요구 사항

- Python 3.10 이상
- 이미지 생성이 가능한 NovelAI 계정
- NovelAI Persistent API Token 또는 계정 이메일/비밀번호

## 설치

```bash
git clone https://github.com/jeong-jimin-github/novelaigen.git
cd novelaigen
python -m pip install -r requirements.txt
```

## 인증 설정

`.env.example`을 `.env`로 복사한 뒤 NovelAI 토큰을 입력합니다.

```env
NAI_API_KEY=YOUR_PERSISTENT_API_TOKEN
```

Persistent API Token은 NovelAI의 **Account → Get Persistent API Token**에서 발급할 수 있습니다. 토큰은 비밀번호처럼 취급하고 Git에 커밋하지 마세요. `.env`는 기본적으로 `.gitignore`에 포함되어 있습니다.

다음 환경변수 이름은 모두 같은 용도로 지원합니다.

- `NAI_API_KEY`
- `NAI_API_TOKEN`
- `NOVELAI_API_KEY`
- `NOVELAI_API_TOKEN`

API Token이 설정되어 있으면 이메일/비밀번호보다 우선합니다. 기존 로그인 방식을 사용하려면 다음과 같이 설정할 수 있습니다.

```env
NAI_EMAIL=you@example.com
NAI_PASSWORD=your_password
```

## JSON 형식

권장 형식은 다음과 같습니다.

```json
{
  "common_prompt": "masterpiece, best quality, amazing quality, very aesthetic, detailed anime illustration",
  "common_negative_prompt": "worst quality, lowres, bad anatomy, watermark",
  "defaults": {
    "model": "nai-diffusion-4-5-full",
    "steps": 28,
    "scale": 6.0,
    "width": 832,
    "height": 1216
  },
  "images": [
    {
      "filename": "scene_01",
      "prompt": "1girl, white dress, flower garden, sunlight"
    },
    {
      "filename": "scene_02",
      "prompt": "1boy, knight armor, sword, dramatic lighting",
      "width": 1216,
      "height": 832
    }
  ]
}
```

최종 프롬프트는 `common_prompt + 이미지별 prompt` 순서로 자동 결합됩니다. 네거티브 프롬프트도 `common_negative_prompt + 이미지별 negative_prompt` 순서로 합쳐집니다. `defaults`의 값은 모든 이미지에 적용되며, 이미지 항목에 같은 키를 적으면 해당 이미지에서만 덮어씁니다.

기존 배열 형식도 하위 호환을 위해 계속 지원합니다.

```json
[
  {
    "filename": "legacy_example",
    "prompt": "1girl, flower garden, best quality",
    "width": 832,
    "height": 1216
  }
]
```

## 실행

```bash
python generate_images.py prompts_example.json
```

출력 폴더를 지정하려면 두 번째 인자를 추가합니다.

```bash
python generate_images.py prompts_example.json my_output
```

기본 출력 폴더는 `output/`이며 Git에서 제외됩니다.

## 주요 설정

이미지별 또는 `defaults`에서 다음 항목을 조정할 수 있습니다.

| 키 | 기본값 | 설명 |
| --- | --- | --- |
| `model` | `nai-diffusion-4-5-full` | NovelAI 이미지 모델 |
| `width` | `832` | 이미지 너비 |
| `height` | `1216` | 이미지 높이 |
| `steps` | `28` | 생성 스텝 |
| `scale` | `6.0` | CFG scale |
| `sampler` | `k_euler_ancestral` | 샘플러 |
| `seed` | `0` | 시드 (`0`은 랜덤) |
| `negative_prompt` | 내장 기본값 | 이미지별 추가 네거티브 프롬프트 |
| `qualityToggle` | `true` | NovelAI quality toggle |
| `autoSmea` | `true` | 자동 SMEA |

## 테스트

실제 NovelAI API 호출 없이 로컬 단위 테스트를 실행할 수 있습니다.

```bash
python -m unittest discover -s tests -v
```

## 보안

- `.env`, API Token, 이메일/비밀번호를 저장소에 커밋하지 마세요.
- Persistent API Token이 노출되면 NovelAI 계정 설정에서 새 토큰을 발급해 기존 토큰을 무효화하세요.
- 이미지 생성은 NovelAI 계정의 현재 구독/Anlas 정책을 따릅니다.

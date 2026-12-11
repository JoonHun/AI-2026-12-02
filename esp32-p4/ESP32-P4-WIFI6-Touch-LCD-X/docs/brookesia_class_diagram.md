# ESP-Brookesia 클래스 다이어그램

- 작성일: 2026-12-09
- 소스: `ESP32-P4-WIFI6-Touch-LCD-X/examples/factory/brookesia/`
- 뷰어: https://www.drawio.com/ → File → Open From → URL (아래 drawio 링크) 또는 아래 Mermaid를 https://app.diagrams.net/#guide 에서 붙여넣기

---

## 1. 앱 클래스 계층 (핵심)

`components/brookesia_app_calculator/esp_brookesia_app_calculator.hpp` 실제 코드 기반.

```mermaid
classDiagram
    direction TB
    class App_base["base::App (추상)"] {
        <<abstract>>
        +String name
        +Config config
        +run()* bool
        +back()* bool
        +close() bool
        +init() bool
        +deinit() bool
        +startRecordResource()
        +stopRecordResource()
    }
    class App_phone["phone::App"] {
        <<abstract>>
        -status_bar_visual_mode
        -navigation_bar_visual_mode
        -launcher_icon
        -app_launcher_page_index
    }
    class Calculator {
        -lv_obj_t* keyboard
        -lv_obj_t* history_label
        -lv_obj_t* formula_label
        -lv_obj_t* result_label
        -double calculate(String)
        -keyboard_event_cb()
        +run() bool
        +back() bool
        +requestInstance() Calculator$
    }
    class MyNewApp {
        <<네가 만들 앱>>
        +run() bool
        +back() bool
    }
    App_base <|-- App_phone
    App_phone <|-- Calculator
    App_phone <|-- MyNewApp
```

**핵심:** `phone::App` 상속 → `run()` / `back()` 2개만 구현하면 앱이 된다.

- 소스 위치:
  - `components/brookesia_core/systems/base/esp_brookesia_base_app.hpp` (line 24: `class App`, line 241: `run()=0`, line 250: `back()=0`)
  - `components/brookesia_core/systems/phone/esp_brookesia_phone_app.hpp` (line 24: `class App : public base::App`)
  - `components/brookesia_app_calculator/esp_brookesia_app_calculator.hpp` (64줄)

---

## 2. 시스템 구조 (기동 흐름)

`main/main.cpp` (340줄) 기반.

```mermaid
classDiagram
    direction LR
    class Board {
        <<components/board>>
        +board_display_start()
        +board_audio_init()
        +board_wifi_connect()
    }
    class Phone {
        <<brookesia_core>>
        +addStylesheet() bool
        +getManager() Manager
    }
    class Manager {
        <<brookesia_core>>
        +installApp(App*) int
        +initAppFromRegistry() bool
        +checkAppID_Valid() bool
    }
    class Stylesheet {
        <<brookesia_core>>
        +core.name
        +STYLESHEET_1280_800_DARK
    }
    class BootLoadingUi {
        <<main>>
        +progress()
        +statusText()
    }
    class Apps["설치되는 앱들"] {
        Calculator
        Squareline
        MusicPlayer
        Camera
        VideoPlayer
        Settings
        DrawPanel
        SpecAnalyzer
        AIChats
    }
    Board --> Phone : 디스플레이 준비 후 생성
    Phone *-- Manager
    Phone *-- Stylesheet : addStylesheet()
    Manager --> Apps : installApp()
    BootLoadingUi --> Phone : 부팅 진행률 표시
```

**기동 순서 (main.cpp):**
1. `board_display_start()` — LCD/LVGL 시작
2. `BootLoadingUi` — 부팅 화면
3. `Phone(disp)` 생성
4. `phone->addStylesheet(STYLESHEET_1280_800_DARK)`
5. `BOOT_APP_GROUPS` 순서대로 `installApp()` (main.cpp line 57~61)
6. Wi-Fi는 UI 늦추지 않게 마지막에 시작

---

## 3. 앱 생명주기

```mermaid
stateDiagram-v2
    direction LR
    [*] --> Registered : ESP_UTILS_REGISTER_PLUGIN_WITH_CONSTRUCTOR
    Registered --> Installed : main.cpp installApp()
    Installed --> Running : 런처 아이콘 클릭 → run()
    Running --> Paused : 다른 앱으로 전환
    Paused --> Running : resume()
    Running --> Closing : 뒤로가기/종료 → back()
    Closing --> Installed : close() + 리소스 자동 정리
```

**리소스 정리 규칙 (중요):**
- `run()` 안에서 `startRecordResource()` ~ `stopRecordResource()` 사이에 만든 화면/애니메이션/타이머는 앱 종료 시 brookesia가 자동 정리
- 이 규칙을 안 지키면 크래시 또는 메모리 누수

---

## 4. 앱 추가/삭제 방법

```
factory/brookesia/components/
├── board/                    ← 유지 (보드 초기화)
├── brookesia_core/           ← 유지 (프레임워크)
├── brookesia_app_calculator/ ← 삭제 가능
├── MusicPlayer/              ← 삭제 가능
├── ...                       ← 삭제 가능
└── my_app/                   ← 신규 (이 구조 복사)
    ├── CMakeLists.txt
    ├── idf_component.yml
    ├── esp_brookesia_app_my_app.hpp
    └── esp_brookesia_app_my_app.cpp
```

삭제 시: `main/main.cpp`의 `BOOT_APP_GROUPS` 배열(line 57~61)에서 앱 이름 제거 + `#include` 제거.

---

## drawio 파일

동일 내용 drawio 파일: `brookesia_class_diagram.drawio` (같은 폴더)
- https://app.diagrams.net → File → Open From → Device → 이 파일 선택
- 직접 편집 가능 (색상, 배치 등)

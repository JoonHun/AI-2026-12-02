/* WiFi station Example

   This example code is in the Public Domain (or CC0 licensed, at your option.)

   Unless required by applicable law or agreed to in writing, this
   software is distributed on an "AS IS" BASIS, WITHOUT WARRANTIES OR
   CONDITIONS OF ANY KIND, either express or implied.
*/

/* ============================================================================================
   [개요] 이 파일이 하는 일
   --------------------------------------------------------------------------------------------
   우리 보드(ESP32-P4)는 Wi-Fi 칩을 내장하지 않았다. Wi-Fi 는 별도 칩인 ESP32-C6 가 담당하고,
   P4 는 SDIO 라는 고속 인터선으로 C6 에게 "이 AP 에 접속해라" 고 명령을 보낸다.

   그런데 이 파일의 코드는 평범한 ESP32 Wi-Fi 예제와 똑같이 생긴 esp_wifi_* API 만 쓴다.
   이유: main/idf_component.yml 이 선언한 esp_wifi_remote / esp_hosted 컴포넌트가
   이 API 호출을 가로채서 SDIO 명령으로 바꿔치기한다.
   => 코드는 "표준 Wi-Fi 코드" 처럼 보이지만 실제로는 C6 를 조종하는 코드다.
   => 여기서는 그 차이를 전혀 신경 쓸 필요가 없다. (그게 이 설계의 목적)

   [전체 흐름]
     app_main()                                  <- 부팅 후 커널이 호출하는 진입점
       1) NVS 초기화                              <- Wi-Fi 가 쓸 플래시 저장구역 마련
       2) wifi_init_sta()
            (a) 이벤트 그룹 생성                  <- "접속 성공 / 접속 실패" 깃발 2 개
            (b) 네트워크 스택 + 이벤트 루프 생성   <- 사건을 받는 접수함
            (c) Wi-Fi 스택 초기화
            (d) 이벤트 핸들러 등록                 <- 사건이 발생할 때 불려갈 callback 지정
            (e) SSID / 비밀번호 설정하고 start()   <- 여기까지가 "요청만 하고 즉시 리턴"
            (f) xEventGroupWaitBits() 에서 대기    <- 실제로 기다리는 곳은 여기 한 군데
       3) 결과 로그 출력 후 리턴
          이 예제는 여기서 끝난다. 실제 앱에서는 이 지점부터 서버 통신을 시작한다.
   ============================================================================================ */

#include <string.h>                 // strcpy 등 문자열 조작 (표준 C)
#include "freertos/FreeRTOS.h"      // FreeRTOS 커널 기본형
#include "freertos/task.h"          // 태스크 생성/대기 (vTaskDelay)
#include "freertos/event_groups.h"  // 이벤트 그룹 = 여러 깃발을 묶은 것. 태스크 간 신호 전달
#include "esp_system.h"             // 시스템 기본 (재부팅, 힙 확인)
#include "esp_wifi.h"               // Wi-Fi API 전부 (여기의 핵심)
#include "esp_event.h"              // 이벤트 발행/구독 시스템 (callback 체계)
#include "esp_log.h"                // ESP_LOGI / ESP_LOGE : 시리얼 로그
#include "nvs_flash.h"              // NVS = Non-Volatile Storage. 플래시에 키=값으로 저장하는 소형 DB

#include "lwip/err.h"               // lwIP(TCP/IP 스택) 에러 코드
#include "lwip/sys.h"               // lwIP 시스템 유틸

/* ============================================================================================
   [컴파일 시점 설정] SSID / 비밀번호는 코드가 아니라 menuconfig 가 정한다
   --------------------------------------------------------------------------------------------
   아래 #define 은 값을 적는 게 아니라, 빌드가 생성한 sdkconfig.h 의 별명이다.
   VS Code > F1 > ESP-IDF: SDK Configuration Editor (menuconfig) > "Example Configuration"
   에서 고르면 이 값들이 바뀐다. 그래서 이 .c 파일을 안 고쳐도 공유기 정보를 바꿀 수 있다.
   ============================================================================================ */
#define EXAMPLE_ESP_WIFI_SSID      CONFIG_ESP_WIFI_SSID        // 붙을 AP 이름
#define EXAMPLE_ESP_WIFI_PASS      CONFIG_ESP_WIFI_PASSWORD    // 비밀번호
#define EXAMPLE_ESP_MAXIMUM_RETRY  CONFIG_ESP_MAXIMUM_RETRY    // 재시도 한도 (넘으면 포기)

/* WPA3(최신 Wi-Fi 보안) 의 세부 옵션.
   SAE = 비밀번호에서 키를 안전하게 만드는 방법, H2E = 그 과정의 부수 기술.
   공유기가 WPA2 라면 이 블록은 사실상 아무 영향도 없다. (일반 가정 공유기는 대부분 WPA2) */
#if CONFIG_ESP_WPA3_SAE_PWE_HUNT_AND_PECK
#define ESP_WIFI_SAE_MODE WPA3_SAE_PWE_HUNT_AND_PECK
#define EXAMPLE_H2E_IDENTIFIER ""
#elif CONFIG_ESP_WPA3_SAE_PWE_HASH_TO_ELEMENT
#define ESP_WIFI_SAE_MODE WPA3_SAE_PWE_HASH_TO_ELEMENT
#define EXAMPLE_H2E_IDENTIFIER CONFIG_ESP_WIFI_PW_ID
#elif CONFIG_ESP_WPA3_SAE_PWE_BOTH
#define ESP_WIFI_SAE_MODE WPA3_SAE_PWE_BOTH
#define EXAMPLE_H2E_IDENTIFIER CONFIG_ESP_WIFI_PW_ID
#endif

/* "이 정도 보안 방식 이상인 AP 만 허용한다" 는 하한선.
   공유기가 WPA2 인데 이 값을 WPA3 로 두면 접속이 거부된다. menuconfig 에서 고른다. */
#if CONFIG_ESP_WIFI_AUTH_OPEN
#define ESP_WIFI_SCAN_AUTH_MODE_THRESHOLD WIFI_AUTH_OPEN
#elif CONFIG_ESP_WIFI_AUTH_WEP
#define ESP_WIFI_SCAN_AUTH_MODE_THRESHOLD WIFI_AUTH_WEP
#elif CONFIG_ESP_WIFI_AUTH_WPA_PSK
#define ESP_WIFI_SCAN_AUTH_MODE_THRESHOLD WIFI_AUTH_WPA_PSK
#elif CONFIG_ESP_WIFI_AUTH_WPA2_PSK
#define ESP_WIFI_SCAN_AUTH_MODE_THRESHOLD WIFI_AUTH_WPA2_PSK
#elif CONFIG_ESP_WIFI_AUTH_WPA_WPA2_PSK
#define ESP_WIFI_SCAN_AUTH_MODE_THRESHOLD WIFI_AUTH_WPA_WPA2_PSK
#elif CONFIG_ESP_WIFI_AUTH_WPA3_PSK
#define ESP_WIFI_SCAN_AUTH_MODE_THRESHOLD WIFI_AUTH_WPA3_PSK
#elif CONFIG_ESP_WIFI_AUTH_WPA2_WPA3_PSK
#define ESP_WIFI_SCAN_AUTH_MODE_THRESHOLD WIFI_AUTH_WPA2_WPA3_PSK
#elif CONFIG_ESP_WIFI_AUTH_WAPI_PSK
#define ESP_WIFI_SCAN_AUTH_MODE_THRESHOLD WIFI_AUTH_WAPI_PSK
#endif

/* ============================================================================================
   [전역 변수] 앞에 static = 이 파일 안에서만 보인다
   ============================================================================================ */

/* FreeRTOS event group to signal when we are connected
   접속 성공/실패를 알릴 "깃발판". 여러 태스크가 함께 보는 신호 등이다. */
static EventGroupHandle_t s_wifi_event_group;

/* The event group allows multiple bits for each event, but we only care about two events:
 * - we are connected to the AP with an IP
 * - we failed to connect after the maximum amount of retries */
#define WIFI_CONNECTED_BIT BIT0   // 0번 깃발: "접속 성공 + IP 확보"
#define WIFI_FAIL_BIT      BIT1   // 1번 깃발: "재시도 한도 초과로 포기"

static const char *TAG = "wifi station";  // 로그 앞에 붙는 이름 (시리얼 로그에서 검색하기 쉽게)

static int s_retry_num = 0;               // 지금까지 몇 번 재시도했는지 세는 카운터


/* ============================================================================================
   [callback] Wi-Fi 쪽에서 사건이 발생할 때 불려가는 함수
   --------------------------------------------------------------------------------------------
   이 함수는 우리가 호출하지 않는다. esp_wifi_* API 가 안에서 사건을 발행하면
   esp_event 시스템이 우리를 호출한다. (= 발행/구독 패턴. 안드로이드의 BroadcastReceiver 와 유사)
   이 함수는 "결과를 알리는 일" 만 하고, 기다리고 있는 본체는 wifi_init_sta() 안에 있다.
   ============================================================================================ */
static void event_handler(void* arg, esp_event_base_t event_base,
                                int32_t event_id, void* event_data)
{
    if (event_base == WIFI_EVENT && event_id == WIFI_EVENT_STA_START) {
        /* Wi-Fi(C6) 가 준비됐다는 사건.
           여기서 첫 접속 시도를 시작한다. (아래 esp_wifi_start() 가 이 사건을 발행한다) */
        esp_wifi_connect();
    } else if (event_base == WIFI_EVENT && event_id == WIFI_EVENT_STA_DISCONNECTED) {
        /* 접속이 끊어졌다는 사건. 처음 접속에 실패했을 때도 이 사건이 온다. */
        if (s_retry_num < EXAMPLE_ESP_MAXIMUM_RETRY) {
            esp_wifi_connect();          // 한도가 남았으니 다시 시도
            s_retry_num++;
            ESP_LOGI(TAG, "retry to connect to the AP");
        } else {
            xEventGroupSetBits(s_wifi_event_group, WIFI_FAIL_BIT);  // 한도 초과 -> 1번 깃발 게양
        }
        ESP_LOGI(TAG,"connect to the AP fail");
    } else if (event_base == IP_EVENT && event_id == IP_EVENT_STA_GOT_IP) {
        /* IP 주소를 받았다는 사건 = 접속 성공. DHCP 까지 끝난 시점.
           이 사건이 와야 비로소 네트워크 통신이 가능한 상태가 된다. */
        ip_event_got_ip_t* event = (ip_event_got_ip_t*) event_data;
        ESP_LOGI(TAG, "got ip:" IPSTR, IP2STR(&event->ip_info.ip));
        s_retry_num = 0;                                               // 성공했으니 카운터 초기화
        xEventGroupSetBits(s_wifi_event_group, WIFI_CONNECTED_BIT);    // 0번 깃발 게양
    }
}

/* ============================================================================================
   [Wi-Fi 접속 담당] 아래 7단계 순서가 곧 실행 순서다
   ============================================================================================ */
void wifi_init_sta(void)
{
    /* (a) 깃발판 만들기 */
    s_wifi_event_group = xEventGroupCreate();

    /* (b-1) 네트워크 스택(lwIP) 초기화
       ESP_ERROR_CHECK(x) = x 가 에러를 반환하면 프로그램을 강제 종료시키는 관용구.
       임베디드는 "에러 나도 계속 돌리면 상태가 이상해진다" 는 철학.
       시리얼에 어떤 함수에서 무슨 에러였는지 찍히고 멈춘다. 이 예제에서 가장 많이 나오는 패턴. */
    ESP_ERROR_CHECK(esp_netif_init());

    /* (b-2) 사건 접수함 만들기 (= 이벤트 루프).
       이 루프가 안 돌아야 Wi-Fi 가 "접속 성공" 이라고 외쳐도 아무도 못 듣는다. */
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    /* (b-3) 네트워크 인터페이스 생성. STA = 클라이언트(접속하는 쪽) 역할. DHCP 처리를 담당 */
    esp_netif_create_default_wifi_sta();

    /* (c) Wi-Fi 스택 초기화. 기본 설정 구조체를 만들고 그대로 넘긴다. */
    wifi_init_config_t cfg = WIFI_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_wifi_init(&cfg));

    /* (d) callback 등록 — 이 순서가 중요하다.
       esp_wifi_start() 가 사건을 발행하기 "전에" 등록해야 첫 사건을 놓치지 않는다.
       ESP_EVENT_ANY_ID = "이 종류(WIFI_EVENT) 의 모든 사건을 내게 보내라" */
    esp_event_handler_instance_t instance_any_id;
    esp_event_handler_instance_t instance_got_ip;
    ESP_ERROR_CHECK(esp_event_handler_instance_register(WIFI_EVENT,
                                                        ESP_EVENT_ANY_ID,
                                                        &event_handler,
                                                        NULL,
                                                        &instance_any_id));
    ESP_ERROR_CHECK(esp_event_handler_instance_register(IP_EVENT,
                                                        IP_EVENT_STA_GOT_IP,
                                                        &event_handler,
                                                        NULL,
                                                        &instance_got_ip));

    /* (e-1) 붙을 AP 정보 채우기. C 언어의 구조체 필드 지정 문법(.필드 = 값) */
    wifi_config_t wifi_config = {
        .sta = {
            .ssid = EXAMPLE_ESP_WIFI_SSID,
            .password = EXAMPLE_ESP_WIFI_PASS,
            /* Authmode threshold resets to WPA2 as default if password matches WPA2 standards (password len => 8).
             * If you want to connect the device to deprecated WEP/WPA networks, Please set the threshold value
             * to WIFI_AUTH_WEP/WIFI_AUTH_WPA_PSK and set the password with length and format matching to
             * WIFI_AUTH_WEP/WIFI_AUTH_WPA_PSK standards.
             */
            .threshold.authmode = ESP_WIFI_SCAN_AUTH_MODE_THRESHOLD,
            .sae_pwe_h2e = ESP_WIFI_SAE_MODE,
            .sae_h2e_identifier = EXAMPLE_H2E_IDENTIFIER,
        },
    };
    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA) );              // 모드 = 클라이언트 (AP 가 아니라 접속하는 쪽)
    ESP_ERROR_CHECK(esp_wifi_set_config(WIFI_IF_STA, &wifi_config) ); // 위에서 채운 설정 적용
    ESP_ERROR_CHECK(esp_wifi_start() );   // Wi-Fi 가동. 여기가 event_handler 의 첫 사건을 촉발한다

    ESP_LOGI(TAG, "wifi_init_sta finished.");

    /* (f) 이 자리에서 접속 결과가 나올 때까지 대기.
       앞선 모든 함수는 "요청만 하고 즉시 리턴" 하는 비동기 호출이었다.
       실제로 기다리는 지점은 이 한 줄이며, 대기 중에도 다른 태스크가 CPU 를 쓴다.
       (02 에서 본 vTaskDelay 와 같은 원리. 바쁜 대기가 아니라 자면서 기다림) */
    EventBits_t bits = xEventGroupWaitBits(s_wifi_event_group,
            WIFI_CONNECTED_BIT | WIFI_FAIL_BIT,   // 두 깃발 중 하나가 올라오면 깨어난다
            pdFALSE,                              // false: 깨어나도 깃발을 내리지 않는다
            pdFALSE,                              // false: 둘 다 필요 없고 하나만 올라와도 된다
            portMAX_DELAY);                       // 무한 대기 (공유기가 없으면 영원히 이 자리)

    /* xEventGroupWaitBits() returns the bits before the call returned, hence we can test which event actually
     * happened. */
    if (bits & WIFI_CONNECTED_BIT) {
        ESP_LOGI(TAG, "connected to ap SSID:%s password:%s",
                 EXAMPLE_ESP_WIFI_SSID, EXAMPLE_ESP_WIFI_PASS);
    } else if (bits & WIFI_FAIL_BIT) {
        ESP_LOGI(TAG, "Failed to connect to SSID:%s, password:%s",
                 EXAMPLE_ESP_WIFI_SSID, EXAMPLE_ESP_WIFI_PASS);
    } else {
        ESP_LOGE(TAG, "UNEXPECTED EVENT");
    }
}

/* ============================================================================================
   [진입점] FreeRTOS 커널이 부팅 후 호출하는 함수. 이름이 app_main 으로 고정이다.
   ============================================================================================ */
void app_main(void)
{
    //Initialize NVS
    /* NVS = 플래시의 작은 저장구역. Wi-Fi 스택이 이걸 쓴다 (교정 데이터, 접속 이력 등).
       처음 써보는 보드이거나 데이터가 깨져 있으면 NO_FREE_PAGES / NEW_VERSION_FOUND 를 반환한다.
       그때는 통째로 지우고 다시 초기화한다. 이 2단 시도는 ESP-IDF 관용구다.
       NVS 없이 esp_wifi_* 를 부르면 조용히 죽는 경우가 많으니 순서를 앞으로 두고 있다. */
    esp_err_t ret = nvs_flash_init();
    if (ret == ESP_ERR_NVS_NO_FREE_PAGES || ret == ESP_ERR_NVS_NEW_VERSION_FOUND) {
      ESP_ERROR_CHECK(nvs_flash_erase());
      ret = nvs_flash_init();
    }
    ESP_ERROR_CHECK(ret);

    ESP_LOGI(TAG, "ESP_WIFI_MODE_STA");
    wifi_init_sta();   // 접속 시작. 리턴하면 이 예제는 끝 (실제 앱에서는 여기서 서버 통신으로 진입)
}

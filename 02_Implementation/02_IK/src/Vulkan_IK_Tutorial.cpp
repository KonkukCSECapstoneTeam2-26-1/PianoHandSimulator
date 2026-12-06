#define GLFW_INCLUDE_VULKAN
#include <GLFW/glfw3.h>

#define GLM_FORCE_RADIANS
#include <glm/glm.hpp>
#include <glm/gtc/matrix_transform.hpp>

#define GLM_ENABLE_EXPERIMENTAL
#include <glm/gtx/euler_angles.hpp>

#include <iostream>
#include <fstream>
#include <iomanip>
#include <sstream>
#include <filesystem>
#include <cmath>
#include <string>
#include <stdexcept>
#include <algorithm>
#include <chrono>
#include <vector>
#include <cstring>
#include <cstdlib>
#include <cstdint>
#include <limits>
#include <array>
#include <optional>
#include <set>
#include <map>

const uint32_t WIDTH = 800;
const uint32_t HEIGHT = 600;

const int MAX_FRAMES_IN_FLIGHT = 2;

const std::vector<const char*> validationLayers = {
    "VK_LAYER_KHRONOS_validation"
};

const std::vector<const char*> deviceExtensions = {
    VK_KHR_SWAPCHAIN_EXTENSION_NAME
};

#ifdef NDEBUG
const bool enableValidationLayers = false;
#else
const bool enableValidationLayers = true;
#endif

VkResult CreateDebugUtilsMessengerEXT(VkInstance instance, const VkDebugUtilsMessengerCreateInfoEXT* pCreateInfo, const VkAllocationCallbacks* pAllocator, VkDebugUtilsMessengerEXT* pDebugMessenger) {
    auto func = (PFN_vkCreateDebugUtilsMessengerEXT)vkGetInstanceProcAddr(instance, "vkCreateDebugUtilsMessengerEXT");
    if (func != nullptr) {
        return func(instance, pCreateInfo, pAllocator, pDebugMessenger);
    }
    else {
        return VK_ERROR_EXTENSION_NOT_PRESENT;
    }
}

void DestroyDebugUtilsMessengerEXT(VkInstance instance, VkDebugUtilsMessengerEXT debugMessenger, const VkAllocationCallbacks* pAllocator) {
    auto func = (PFN_vkDestroyDebugUtilsMessengerEXT)vkGetInstanceProcAddr(instance, "vkDestroyDebugUtilsMessengerEXT");
    if (func != nullptr) {
        func(instance, debugMessenger, pAllocator);
    }
}

struct QueueFamilyIndices {
    std::optional<uint32_t> graphicsFamily;
    std::optional<uint32_t> presentFamily;

    bool isComplete() {
        return graphicsFamily.has_value() && presentFamily.has_value();
    }
};

struct SwapChainSupportDetails {
    VkSurfaceCapabilitiesKHR capabilities;
    std::vector<VkSurfaceFormatKHR> formats;
    std::vector<VkPresentModeKHR> presentModes;
};

struct UniformBufferObject {
    alignas(16) glm::mat4 model;
    alignas(16) glm::mat4 view;
    alignas(16) glm::mat4 proj;
};

struct MeshPushConstants {
    float dt;
    float u_Time;
    uint32_t numWorkGroups;
    float youngsModulus;
    float poissonsRatio;
    uint32_t colorOffset;
	uint32_t colorCount;
};

struct Vertex {
    glm::vec3 pos;
    glm::vec3 color;
};

struct JointLimits {
    glm::vec2 flexionExtension; // x: Minimum Extension y: Maximum Flexion
    glm::vec2 abductionAdduction; // x: Minimum Adduction, y: Maximum Abduction
    glm::vec2 axialTwist; // x: Minimum Axial Twist, y: Maximum Axial Twist
};

struct Joint {
    glm::vec3 localPos;         // length of bone
	glm::vec3 pos; 		  // global position (computed from localPos and parent's transform)
    glm::vec3 angle;            // 
    JointLimits limits;
    glm::mat4 globalTransform;  // finally computed global transform
};

struct Finger {
    std::vector<Joint> joints;
	glm::vec3 rootOffset; // root joint position relative to the wrist
    // joints[0] 회전 뒤, 첫 마디 앞에 들어가는 고정 회전. 엄지 손허리뼈의 기준 자세 방향·맞섬 roll (검지~소지는 단위 행렬)
    glm::mat4 baseRot = glm::mat4(1.0f);
    // MetaHuman 기준 자세 각도 (IK 각도 부호: flex + = 굽힘, abd + = 엄지 쪽). CSV 에는 IK 각도에서 이 값을 빼서 쓴다.
    float refFlexDeg[3] = { 0.0f, 0.0f, 0.0f };
    float refAbdDeg = 0.0f;
};

bool getValidLine(std::ifstream& file, std::string& line) {
    while (std::getline(file, line)) {
        if (line.empty()) continue;

        size_t first = line.find_first_not_of(" \t\r\n");
        if (first == std::string::npos) continue;
        if (line[first] == '#') continue;

        return true;
    }

    return false;
}

struct NoteEvent {
    float time_ms;
    int pitch;
    int velocity;
    float duration_ms;
    int hand;
    int finger;
    // 손가락이 실제로 건반을 누르는 시간. 페달로 늘어난 소리 길이(duration_ms)와 달리
    // 손가락은 이 시점에 건반에서 떨어지므로, 눌림 판정은 반드시 이 값을 기준으로 한다.
    float key_hold_ms;
    // 운지법이 화음(온셋)마다 낸 손목 회전 목표(도, 두 손 공통 해부학 부호, 14_Wrist_Handoff_Request.md 3절).
    // yaw + = 새끼손가락 쪽으로 돌림, roll + = 엄지 쪽을 들어 올림. 계단 모양 값이라 IK 가 보간한다.
    float wrist_yaw_deg = 0.0f;
    float wrist_roll_deg = 0.0f;
    // (선택) 운지법이 손가락 배치에서 역산한 손목 가로 위치 mm (원점 A0 왼쪽 모서리). 기본 CSV 에는 없고,
    // 비교 실험용으로 13번 열 뒤(18번)에 붙인 CSV 를 줄 때만 읽는다. 없으면 NaN.
    float wrist_x_mm = std::numeric_limits<float>::quiet_NaN();
};

// 흰 건반 폭 0.45 = 실제 2.3 cm 로 IK 단위를 정함 (1 단위 = 약 5.1 cm). 손가락 마디 길이도 이 단위로 환산한다(kSegmentCm).
// getKeyLayout()과 initPianoKeyboard()가 반드시 이 값을 공유해야 건반 메시와 타겟 좌표가 어긋나지 않음.
// IK 단위는 처음 정한 그대로 둔다(흰 건반 0.45 = 2.3 cm 였던 환산, 1 단위 = 5.11 cm). 타건 지점·여유값이 이 단위로 맞춰져 있음.
const float kIkUnitPerCm = 0.45f / 2.3f;
// 흰 건반 폭은 01_Fingering 과 같은 값: 옥타브 164.0 mm / 7 = 23.43 mm (shared_constants.py WHITE_KEY_WIDTH_MM).
// 2.3 cm 로 두면 옥타브마다 3 mm 씩 짧아져, 운지법이 가정한 손 뻗음 거리와 IK 건반 거리가 어긋났다.
const float kWhiteKeyWidthCm = 16.4f / 7.0f;
const float kWhiteKeyWidth = kWhiteKeyWidthCm * kIkUnitPerCm;   // = 0.458 IK 단위

// 건반 앞뒤 치수: UE 피아노 PH_Piano(APianoKeyboardActor)와 같은 값 (Docs/Kyungmin/UE_Piano_Keyboard_Spec_for_Seunghyun.md 3장).
// x 0 = 흰 건반 앞 끝(손목 쪽), + = 피아노 안쪽. 예전 IK 건반은 흰 0.5~1.6 / 검은 0.9~1.4 로 짧고 UE 와 달랐다.
const float kWhiteKeyFrontX = 0.0f,                 kWhiteKeyBackX = 15.0f * kIkUnitPerCm;   // 0 ~ 2.935 (길이 15 cm)
const float kBlackKeyFrontX = 5.5f * kIkUnitPerCm,  kBlackKeyBackX = 15.0f * kIkUnitPerCm;   // 1.076 ~ 2.935 (길이 9.5 cm)
const float kWhiteKeyGap = 0.15f * kIkUnitPerCm;                                              // 흰 건반 사이 틈 0.15 cm
// 누름: UE 는 건반 앞 끝을 1.0 cm 내리고, 회전축이 앞 끝에서 40 cm 뒤라 안쪽일수록 덜 내려간다(문서 4장).
// IK 손끝도 누르는 동안 그만큼 내려가야 UE 에서 손끝이 눌린 건반 위로 뜨지 않는다.
const float kKeyPressDropCm = 1.0f, kKeyPivotCm = 40.0f;
float keyPressDrop(float x, bool isBlack) {
    const float fromFrontCm = (x - (isBlack ? kBlackKeyFrontX : kWhiteKeyFrontX)) / kIkUnitPerCm;
    return kKeyPressDropCm * std::clamp((kKeyPivotCm - fromFrontCm) / kKeyPivotCm, 0.0f, 1.0f) * kIkUnitPerCm;
}

// 손가락별 마디 길이(cm): joints[0]->[1], [1]->[2], [2]->손끝. 검지~소지는 첫마디/중간마디/끝마디(뿌리 = MCP),
// 엄지는 손허리뼈/첫마디/끝마디(뿌리 = CMC, thumb_01_r)다. MetaHuman 엄지는 손허리뼈가 thumb_01 이라 마디가 하나씩 밀린다.
// MetaHuman 오른손 실측 (Scripts/dump_hand_proportions.py, MeasureHand). 원위 마디는 뼈가 없어 피부 정점까지 잰 값이고,
// 2026-11-30 끝마디까지 전부 에셋 실측으로 교체 (Docs/Kyungmin/Hand_Asset_Measurements.md 1절, Scripts/dump_hand_bones.py).
const float kSegmentCm[5][3] = {
    { 4.08f, 2.39f, 2.59f },   // 엄지: 손허리뼈 / 첫마디 / 끝마디
    { 4.01f, 1.96f, 2.13f },   // 검지
    { 4.33f, 2.56f, 1.98f },   // 중지
    { 3.74f, 2.84f, 1.80f },   // 약지
    { 2.55f, 1.56f, 1.92f },   // 소지
};

// 손가락 뿌리 위치: 손 좌표계(원점 = 손목 hand_r) cm, { 앞, 옆(+ = 새끼 쪽), 손바닥 쪽(+ = 아래) }. 같은 문서 2절.
// 엄지는 CMC(thumb_01), 나머지는 MCP. 뿌리 줄은 새끼 쪽으로 갈수록 손목 쪽으로 물러나고 검지·소지는 조금 아래에 있다.
const float kRootCm[5][3] = {
    { 2.03f, -1.92f, 1.78f },  // 엄지
    { 7.81f, -1.92f, 0.89f },  // 검지
    { 7.65f,  0.00f, 0.00f },  // 중지
    { 6.98f,  1.87f, 0.21f },  // 약지
    { 6.30f,  3.47f, 0.89f },  // 소지
};
// MetaHuman 기준 자세 각도(도). 같은 문서 3절. 굽힘 + = 손바닥 쪽, 벌림 + = 새끼 쪽(손 앞 축 기준).
// 임포터는 UE 각도 = 기준 자세 + CSV 각도로 넣으므로, IK 는 일자 0도 기준으로 풀고 CSV 에 쓸 때 이 값을 뺀다(5절 방법 1).
// 엄지 joints[0](CMC)은 기준 방향을 baseRot 로 따로 넣으므로 0 이고, CSV 값이 곧 손 기준 축 변화량이다(임포터 CMC 리타깃과 같음).
const float kRefFlexDeg[5][3] = {
    {  0.0f, 20.0f, 10.0f },   // 엄지: CMC(baseRot) / MCP / IP
    { 20.0f, 12.0f,  4.0f },   // 검지
    { 24.0f, 20.0f,  4.0f },   // 중지
    { 18.0f, 25.0f,  5.0f },   // 약지
    { 12.0f, 20.0f,  4.0f },   // 소지
};
const float kRefAbdDeg[5] = { 0.0f, 3.0f, 7.3f, 16.9f, 25.5f };
// 엄지 손허리뼈 기준 방향: 손 앞 축에서 엄지 쪽 30.8도, 손바닥 쪽 25.2도, 자기 축으로 약 80도 roll(맞섬).
// roll 때문에 MCP/IP 경첩이 아래가 아니라 손바닥 안쪽(새끼 쪽)으로 굽는다. UE thumb_02/03 이 로컬 yaw 로 굽는 방향과 같다.
const float kThumbMetaYawDeg = 30.8f, kThumbMetaPitchDeg = 25.2f, kThumbMetaRollDeg = 80.0f;
// 기준 자세 엄지 끝 { 앞, 옆(+ 새끼 쪽) } cm (같은 문서 2절). 손목 목표에서 엄지가 누를 자리는 여기서 kThumbLaneReachCm 만큼 앞.
const float kThumbRefTipCm[2] = { 9.54f, -4.01f };
// 0 / ±1 / ±2 / ±3 비교(deb_clai 오른손): 앞으로 뺄수록 엄지 오차가 커지고, -1 이 엄지·전체 오차와 관절 튐의 균형이 가장 좋았다.
const float kThumbLaneReachCm = -1.0f;

// 엄지 뿌리(CMC)가 다른 손가락 뿌리(MCP 줄 = 손목 x)보다 손목 쪽으로 물러난 거리(cm). 해부학 추정값, thumb_01 실측 전.
// 뿌리만 빼면 엄지가 건반에 닿지 않으므로(오차 1 cm 이상 26% -> 72%) 엄지 타건 지점을 앞으로 당긴다(getFingerPressPosition).
const float kThumbRootBackCm = 4.5f;
// 엄지 뼈대 축에서 스키닝된 피부 아래쪽(건반 쪽)까지 두께(cm). 진단 출력(REST thumb clearance)의 기준.
const float kThumbSkinCm = 1.0f;

// 비교 측정용 스위치. 환경 변수를 "0" 으로 주면 끈다 (기본은 켬). 셋 다 끄면 손바닥·손목 회전 도입 전과 같은 결과가 나온다.
//   PH_PALM=0        손바닥 길이 0 (손가락 뿌리가 손목 위치에 붙음)
//   PH_WRIST_ROT=0   운지법 yaw/roll 을 읽지 않음
//   PH_WRIST_DEPTH=0 손목 앞뒤 이동을 예전 비율(검은 건반 깊이의 30%)로 되돌림
static bool envFlagOn(const char* name) {
    const char* v = std::getenv(name);
    return !(v && std::string(v) == "0");
}
const bool gUsePalm = envFlagOn("PH_PALM");
const bool gUseWristRotation = envFlagOn("PH_WRIST_ROT");
const bool gUseWristDepth = envFlagOn("PH_WRIST_DEPTH");
//   PH_WRIST_X_FINGERING=1  손목 좌우 위치를 운지법 wrist_x_mm(CSV 18번 열)으로 (앞뒤 깊이는 IK 계산 그대로)
//   PH_PRESS_X=0     타건 깊이를 예전 고정값(흰 0.8 / 검은 1.3, 엄지만 앞으로 당김)으로 되돌림
const bool gUseBestPressX = envFlagOn("PH_PRESS_X");
const bool gUseFingeringWristX = std::getenv("PH_WRIST_X_FINGERING") && std::string(std::getenv("PH_WRIST_X_FINGERING")) == "1";
//   PH_ABD_DIFF=1    이웃 손가락(검지~소지) 뿌리 벌림 차이 제한, 쉬는 손가락만 고침 (기본, 2026-12-06 부터)
//   PH_ABD_DIFF=0    끔 (12/6 전 동작). deb_clai 끔 -> 켬: 겹침 오른손 6.9 -> 5.2%, 왼손 5.4 -> 1.4%, 손끝 오차 그대로
//   PH_ABD_DIFF=2    같은 제한을 누르는 손가락까지 반씩 나눠 고침 (손끝 오차 +0.07~0.24 cm 라 권장하지 않음)
static int envInt(const char* name, int def) {
    const char* v = std::getenv(name);
    return v ? std::atoi(v) : def;
}
const int gAbdDiffMode = envInt("PH_ABD_DIFF", 1);
const float kAbdDiffMinDeg = static_cast<float>(envInt("PH_ABD_DIFF_MIN", -5));   // 서로 다가감 한계 (- = 모임)
const float kAbdDiffMaxDeg = static_cast<float>(envInt("PH_ABD_DIFF_MAX", 30));   // 서로 벌어짐 한계
//   PH_THUMB_REST_LIFT_MM  쉬는 엄지 뼈대 최저점(MCP/IP/끝)의 건반 윗면 위 높이(mm, 기본 18 = 피부 약 1 cm + 틈 0.8 cm)
//   PH_THUMB_CMC_EXT       엄지 CMC 젖힘 한계(도, 기본 25). 5 / 15 를 함께 주면 예전 대기 자세와 거의 같다
// deb_clai 오른손 비교(뼈대 최저점 < 1 cm 비율 / 엄지 흰 건반 1 cm 이내): 예전 85.8 / 74.3%, 젖힘 15 + 18 mm 52.1 / 74.3%
// (젖힘 한계에 걸려 포화), 20 + 18 mm 5.2 / 73.3%, 25 + 18 mm 0.8 / 72.9%, 30 + 18 mm 0.8 / 72.7%.
const float kThumbRestLiftMm = static_cast<float>(envInt("PH_THUMB_REST_LIFT_MM", 18));
//   PH_REST_DROP_MM  쉬는 손가락 대기 목표 높이를 엄지 포함 전부 같은 만큼 낮춤(mm, 기본 3, 0 = 낮추기 전).
//   deb_clai 오른손 0 / 2 / 3 / 5 mm: 쉬는 중지 손끝 1.32 / 1.13 / 1.03 / 0.82 cm, 새끼 p10 0.53 / 0.33 / 0.23 / 0.03 cm,
//   이웃 겹침 5.1 / 6.0 / 6.8 / 9.0%, 손끝 정확도는 변화 없음. 5 mm 는 새끼가 건반에 닿을 정도라 3 mm.
const float kRestDropMm = static_cast<float>(envInt("PH_REST_DROP_MM", 3));
//   PH_REST_SPLAY_PCT  쉬는 손가락 좌우 줄의 벌림을 중지 기준으로 몇 % 남길지(기본 50, 100 = MetaHuman 기준 자세 벌림 그대로).
//   기준 자세는 손가락을 펼친 자세(약지 16.9 / 소지 25.5도, 중지 7.3도)라 쉬는 약지가 중지에서 멀리 뻗었다.
//   deb_clai 오른손, 중지도 쉬는 프레임의 약지-중지 손끝 간격(뿌리 간격 1.87 cm) 100 / 50 / 0%: 2.74 / 2.28 / 1.83 cm,
//   약지 거의 다 편(뿌리->손끝 > 0.9 길이) 프레임 35.8 / 24.1 / 17.0%, 손끝 정확도·겹침 변화 없음. 0% 는 손가락이 나란해 뻣뻣해 보여 50%.
const float kRestSplayPct = static_cast<float>(envInt("PH_REST_SPLAY_PCT", 50));
//   PH_PINKY_SIDE_MM  새끼가 누르는 동안 손목 목표를 손 좌표계 새끼 쪽으로 옮기는 거리(mm, 기본 10, 0 = 끔).
//   새끼는 짧아 화음(특히 엄지와 옥타브)에서 손목 평균 위치로는 옆으로도 모자랐다(손끝이 목표보다 0.89 cm 엄지 쪽).
//   deb_clai 오른손 0 / 5 / 10 / 15 / 20 / 30 mm: 새끼 실패(>= 1 cm) 40.5 / 37.7 / 25.3 / 24.3 / 22.7 / 42.7%,
//   엄지 25.7 / 28.6 / 30.2 / 33.1 / 34.2 / 35.9%, 중지 6.4 / 6.4 / 6.3 / 16.8 / 17.0 / 19.6%. 엄지가 같이 누를 때 빼면 효과가 거의 없었다(38.0%). (운지 3fc7022 이전 측정)
const float kPinkySideMm = static_cast<float>(envInt("PH_PINKY_SIDE_MM", 10));
//   PH_PINKY_DROP_MM  새끼가 누르는 동안 손목을 낮추는 거리(mm, 0 = 끔). 새끼는 손목 높이에서 아래로 닿지 않아 PIP/DIP 를 다 편
//   막대 자세로 뻗었다(뿌리->목표 거리가 손가락 길이의 1.1 배 이상). 이 동안은 다른 손가락 관절이 손목보다 위로 올라올 수 있다.
//   deb_clai 오른손(새 운지 3fc7022, yaw 6 + 옆 10 mm 기준) 0 / 10 / 15 / 20 mm: 새끼 실패 32.2 / 22.7 / 21.6 / 21.2%, 새끼 MCP/PIP/DIP
//   65/-1/3 -> 42/20/21 -> 30/33/26 -> 17/47/29도, 전체 손끝 평균 0.55 / 0.52 / 0.51 / 0.51 cm, 손가락 관절이 손목 위인 프레임
//   0.1 / 20 / 26 / 28% (새끼가 누르는 동안). 새끼가 자연스럽게 굽는 15 mm.
const float kPinkyDropMm = static_cast<float>(envInt("PH_PINKY_DROP_MM", 15));
//   PH_LOOKAHEAD_MS  곧 칠 음(운지법)을 이 시간(ms) 앞부터 미리 본다 (기본 250, 0 = 끔). 손목은 다음 화음 자리 쪽으로, 쉬는 손가락은
//                    다음에 칠 건반 위로 미리 다가간다. 가까워질수록(남은 시간 / PH_LOOKAHEAD_MS 이 줄수록) 강하게.
//   PH_LOOKAHEAD_WRIST_PCT  누르는 음이 있는 동안 손목이 다음 화음 쪽으로 옮겨 가는 최대 비율(%). 누르는 음이 없으면 100%.
const float kLookaheadMs = static_cast<float>(envInt("PH_LOOKAHEAD_MS", 250));
const float kLookaheadWristPct = static_cast<float>(envInt("PH_LOOKAHEAD_WRIST_PCT", 50));
//   PH_LOOKAHEAD_EARLY_MS  쉬는 손가락이 다음 건반 위에 다 옮겨 가 있을 시점을 음 시작보다 이만큼 앞당긴다(ms). 손끝 목표 보간 지연 보상
const float kLookaheadEarlyMs = static_cast<float>(envInt("PH_LOOKAHEAD_EARLY_MS", 0));
//   PH_REACH_FIX=1   도달 범위 보정: 누르는 손가락이 손목 목표에서 닿지 않으면 손목 목표를 옮긴다 (0 = 끔).
//                    엄지를 빼면 손목이 약지·새끼 쪽으로만 끌려가 엄지 실패가 16.8 -> 39.0% 로 늘었다(오른손). 엄지는 거리 조건만.
//                    (1) 뿌리 -> 타건 지점 거리가 손가락 길이의 PH_REACH_PCT % 를 넘으면 넘친 만큼 그쪽으로,
//                    (2) 필요한 벌림 각이 PH_REACH_ABD_DEG 를 넘으면 넘친 만큼 옆으로. 손가락별 보정을 평균해 4번 반복한다.
//   PH_REACH_ROLL_DEG  높이가 모자란 손가락이 새끼 쪽이면 손목을 새끼 쪽으로 굴려(roll) 먼저 메운다. 최대 각도(도, 0 = 끔)
//   PH_REACH_DROP_MM   남은 높이 부족을 손목을 낮춰 메우는 최대 거리(mm)
//   PH_REACH_SIDE_MM   앞뒤·좌우 보정 최대 거리(mm)
//   deb_clai (12/6, 미리 보기 250 ms), 손끝 1 cm 이상 엄지/검지/중지/약지/새끼 · 평균 · 손가락 관절이 손목 위인 프레임:
//     끔        오른손 16.8/6.2/11.9/39.9/26.2% 0.51 cm 27.5%   왼손 29.2/7.3/25.0/5.0/47.3% 0.67 cm 28.5%
//     PCT 100   오른손 16.9/4.6/ 8.3/ 4.5/ 9.1% 0.30 cm 36.4%   왼손 30.9/11.2/9.8/3.4/35.3% 0.55 cm 34.0%   (기본)
//     PCT 95 / 90 / 85 는 손목이 더 낮아지고(손목 위 39 / 46 / 59%) 엄지가 나빠짐(오른손 17.3 / 23.3 / 39.4%).
//     roll 끔(PCT 90): 오른손 엄지 27.5% (켬 23.3%), 새끼 12.8% (11.7%). 옆 30 mm / 벌림 25도 / roll 12도 / 낮춤 8 mm 는 차이 작음.
//     남은 문제: 왼손 새끼는 여전히 벌림 한계에 27% 걸린다(옆 보정이 거의 듣지 않음).
const int gReachFix = envInt("PH_REACH_FIX", 1);
const float kReachPct = static_cast<float>(envInt("PH_REACH_PCT", 100));
const float kReachAbdDeg = static_cast<float>(envInt("PH_REACH_ABD_DEG", 30));
const float kReachRollMaxDeg = static_cast<float>(envInt("PH_REACH_ROLL_DEG", 8));
const float kReachDropMaxMm = static_cast<float>(envInt("PH_REACH_DROP_MM", 15));
const float kReachSideMaxMm = static_cast<float>(envInt("PH_REACH_SIDE_MM", 20));
//   PH_IK_DUAL=1     두 출발점 IK: 매 프레임 0도에서 푼 답과 직전 프레임 각도에서 푼 답을 둘 다 구해, 직전 각도 답의 손끝 오차가
//                    0도 답보다 PH_IK_DUAL_TOL_MM 넘게 나쁘지 않으면 그 답(연속성)을, 아니면 0도 답을 쓴다 (0 = 끔, 0도 답만).
//                    목표가 도달 범위 끝이면 0도 출발 풀이가 수렴하지 못한 채 여러 관절이 한계에 걸려 멈추고, 멈추는 자세가
//                    목표의 작은 변화에도 바뀌어 프레임마다 두 자세를 오갔다(UE 왼손 엄지 떨림: MCP 10도 넘는 변화 520회 중
//                    다음 프레임에 바로 되돌아온 것 18%). 0도 답을 늘 후보로 두므로 웜스타트의 국소해 고착은 2 mm 안에서만 허용된다.
//   PH_IK_DUAL=2     엄지에만 적용 (기본, 12/6 부터). 모든 손가락(=1)에 쓰면 직전 각도 출발 답이 자연 자세로 돌아갈 힘이 없어 끝마디(DIP)가
//                    손등 쪽으로 흘러간다(중지 DIP 젖힘 -5도 넘는 프레임 0 -> 33 / 45%, 오른손 / 왼손).
const int gIkDual = envInt("PH_IK_DUAL", 2);
//   deb_clai (12/6, 도달 범위 보정 켬). 지그재그 = 3도 넘게 움직였다가 다음 프레임에 3도 넘게 되돌아옴 (Scripts/ik_jitter_report.py 기준),
//   오른손 / 왼손:
//                         지그재그 전체   그중 엄지    PIP/DIP 젖힘(-5도↓)   손끝 1 cm 이상 엄지   손끝 평균
//     끔                  1048 / 2109    341 / 803    0.3 / 0.3%            16.9 / 25.3%          0.30 / 0.51 cm
//     =1 (모든 손가락) 10 mm  771 / 1345    188 / 232    8.5 / 10.9%           14.0 / 19.9%          0.30 / 0.49 cm
//     =2 (엄지만)  5 mm    953 / 1584    246 / 278    0.3 / 0.3%            13.7 / 18.7%          0.30 / 0.49 cm
//     =2 (엄지만) 10 mm    895 / 1538    188 / 232    0.3 / 0.3%            14.0 / 19.9%          0.30 / 0.49 cm
//     =2 (엄지만) 20 mm    861 / 1496    154 / 190    0.3 / 0.3%            14.0 / 19.9%          0.30 / 0.50 cm   (기본 허용 오차)
//   =1 은 끝마디가 손등 쪽으로 흘러가고(중지 DIP 33 / 45% 프레임), 허용 오차 20 mm 에서는 왼손 새끼도 35.3 -> 37.4% 로 나빠졌다.
//   항상 직전 각도 답(허용 오차 무한, =1)은 검지·중지·약지가 국소해에 갇혔다(오른손 약지 4.5 -> 21.6%).
//   =2 는 엄지 풀이만 두 번이라 내보내기 시간이 약 10% 늘어난다.
const float kIkDualTolMm = static_cast<float>(envInt("PH_IK_DUAL_TOL_MM", 20));
//   PH_WRIST_YAW_BASE_DEG  운지법 손목 yaw 에 더하는 기본 각도(도, + = 새끼 쪽으로 꺾음, 기본 6). 손가락을 편 손에서 새끼 끝이
//   엄지 끝보다 2.7 cm 앞이라 엄지-새끼 선이 건반 줄과 약 12도 어긋난다. 새끼 쪽으로 꺾으면 엄지가 앞으로 나와 덜 뻗는다.
//   deb_clai 오른손(옆 10 mm) 0 / 6 / 12 / 18도: 엄지 실패 30.2 / 19.0 / 13.7 / 31.6%, 새끼 25.3 / 35.4 / 37.4 / 48.6%, 전체 0.54 / 0.50 / 0.52 / 0.57 cm
//   (운지 3fc7022 이전 측정). 12도 이상은 운지법 yaw 와 더해 한계 25도에 자주 걸린다.
const float kWristYawBaseDeg = static_cast<float>(envInt("PH_WRIST_YAW_BASE_DEG", 6));
const float kThumbCmcExtDeg = static_cast<float>(envInt("PH_THUMB_CMC_EXT", 25));
// 손목 위치 (UE 쪽에서도 코드 수정 없이 다시 내보낼 수 있게 환경 변수로 연다. 문서: 06_Project/.../Data/IKExport/README.md)
//   PH_WRIST_HEIGHT_MM  손목 기본 높이 = 흰 건반 윗면 위 거리(mm, 기본 59 = 0.65 단위). 이동 중 아치·검은 건반 보정은 이 위에 더해진다
//   PH_WRIST_REACH_MM   손가락 뿌리 줄 -> 누를 건반까지 앞쪽 거리(mm, 기본 36 = 0.7 단위). 작을수록 손목이 건반 쪽(앞)으로 간다
static float envFloat(const char* name, float def) {
    const char* v = std::getenv(name);
    return v ? static_cast<float>(std::atof(v)) : def;
}
const float kWhiteKeyTopY = -0.5f;   // 흰 건반 윗면 높이 (initPianoKeyboard 의 whiteTopY 와 같음)
const float kWristBaseY = std::getenv("PH_WRIST_HEIGHT_MM")
    ? kWhiteKeyTopY + envFloat("PH_WRIST_HEIGHT_MM", 0.0f) * 0.1f * kIkUnitPerCm : 0.65f;
const float kWristReachMargin = std::getenv("PH_WRIST_REACH_MM")
    ? envFloat("PH_WRIST_REACH_MM", 0.0f) * 0.1f * kIkUnitPerCm : 0.7f;

// 손바닥: 손목(MetaHuman hand_r) -> 손가락 뿌리 줄(MCP) 거리(cm). 실측 7.2~8.1 cm(dump_hand_proportions.py)의 중간값.
// 손바닥이 없으면 손목을 돌려도 손가락 뿌리가 제자리에서 돌기만 해서, 회전이 손 전체 위치에 영향을 주지 못한다.
const float kPalmCm = 7.6f;
const float kPalmUnits = gUsePalm ? kPalmCm * kIkUnitPerCm : 0.0f;

// 손목 회전 목표의 IK 쪽 한계. 운지법 출력 범위(yaw ±35, roll ±20)는 힌트이고, 최종 판단은 IK 가 한다(14번 문서 7절).
// 실제 손목 요측/척측 편위는 약 20/30도라 yaw 는 ±25 로 둔다.
const float kWristYawLimitDeg = 25.0f;
const float kWristRollLimitDeg = 20.0f;
// roll 은 절반만 반영한다. 손을 기울이면 손가락 굽힘 평면도 기울어 굽힐 때 손끝이 옆으로 밀리므로, 롤을 다 쓰면
// 검지~약지 오차가 커진다(deb_clai 오른손: 롤 1.0 손끝 평균 0.59 cm / 엄지-흑건 0.50, 0.5 -> 0.56 / 0.56, 0 -> 0.55 / 0.62).
const float kWristRollGain = 0.5f;

// 검은 건반(안쪽 X)을 누를 때 손목이 따라 들어가는 비율. 예전 0.3 은 손목 앞뒤 이동이 0~0.8 cm 뿐이라
// 검은 건반 깊이 차이를 손가락이 거의 다 뻗어서 메웠다. 0.5 / 0.7 / 1.0 비교에서 0.7 이 엄지·전체 오차 균형이 가장 좋았다.
// UE 건반 치수(검은 건반이 0.9 cm 더 안쪽에서 시작)로 바꾼 뒤 다시 비교: 0.7 / 1.0 / 1.3 / 1.6 중 1.0 이 흰 건반 엄지를
// 지키면서 전체 오차가 가장 낮았다. 엄지·소지가 검은 건반을 칠 때는 kWristDepthGainShortOnBlack 을 따로 쓴다.
const float kWristDepthGain = gUseWristDepth ? 1.0f : 0.3f;
// 엄지·소지는 짧아서 검은 건반(앞 끝 x 1.076)까지 손가락만으로 닿지 못했다(소지 검은 건반 0%). 이 둘이 검은 건반을 칠 때만
// 손목을 깊이 차이의 2.5 배만큼 들인다. 모든 음에 크게 주면 엄지 흰 건반이 88 -> 59% 로 떨어졌다. 2.0 / 2.5 / 3.0 비교.
const float kWristDepthGainShortOnBlack = gUseWristDepth ? 2.5f : 0.3f;

// 손목 회전(손 좌표계 -> IK 월드). IK 축: x = 건반 안쪽(손가락 방향), y = 위, z = 좌우(오른손 새끼 쪽이 +z).
// yaw 는 세로(y)축, roll 은 팔뚝(x)축 회전이며 yaw 를 먼저(바깥에) 적용한다.
//   오른손: 손가락이 +z(새끼 쪽)로 향하려면 y축 -회전, 엄지(-z) 쪽이 들리려면 x축 +회전
//   왼손:   새끼가 -z 쪽이라 둘 다 부호가 반대
glm::mat3 wristRotation(int hand, float yawDeg, float rollDeg) {
    const float s = (hand == 1) ? 1.0f : -1.0f;
    glm::mat4 r = glm::rotate(glm::mat4(1.0f), -s * glm::radians(yawDeg), glm::vec3(0.0f, 1.0f, 0.0f));
    r = glm::rotate(r, s * glm::radians(rollDeg), glm::vec3(1.0f, 0.0f, 0.0f));
    return glm::mat3(r);
}

struct KeyLayout {
    bool isBlack;
    float z; // 건반의 중심 Z 위치 (getKeyPosition의 손끝 목표 Z와 동일한 좌표계)
};

KeyLayout getKeyLayout(int pitch) {
    // 옥타브 내 반음 인덱스(0=C, 1=C#, ... 11=B)와 옥타브 번호(Middle C=60 기준 0)
    int semitoneFromC4 = pitch - 60;
    int octave = (int)std::floor(semitoneFromC4 / 12.0f);
    int noteInOctave = semitoneFromC4 - octave * 12; // 0~11

    // 반음 인덱스별 흰 건반 여부
    static const bool isBlackKey[12] = { false, true, false, true, false, false, true, false, true, false, true, false };
    // 반음 인덱스가 속하는(또는 바로 왼쪽에 있는) 흰 건반의 옥타브 내 순서(0~6: C D E F G A B)
    static const float whiteKeyIndex[12] = { 0.0f, 0.0f, 1.0f, 1.0f, 2.0f, 3.0f, 3.0f, 4.0f, 4.0f, 5.0f, 5.0f, 6.0f };

    // 한 옥타브에는 흰 건반이 7개뿐이므로, 반음 12개를 균등 배치하지 않고 흰 건반 폭 기준으로 배치
    float whiteKeyWidth = kWhiteKeyWidth;
    float octaveOffset = octave * 7.0f * whiteKeyWidth;
    float zPos = octaveOffset + whiteKeyIndex[noteInOctave] * whiteKeyWidth;

    bool isBlack = isBlackKey[noteInOctave];
    if (isBlack) {
        zPos += whiteKeyWidth * 0.5f;   // 두 흰 건반의 경계(정중앙). 01_Fingering 과 같은 배치 (치우침 없음)
    }

    return { isBlack, zPos };
}

glm::vec3 getKeyPosition(int pitch) {
    KeyLayout layout = getKeyLayout(pitch);

    // 흰 건반은 손목 쪽 가까운 앞부분을 누르고, 검은 건반은 안쪽 깊숙히(손목에서 먼 쪽) 위치해 더 뻗어야 함
    // 검은 건반은 흰 건반보다 짧고 높게 솟아있어, 더 높은 위치(Y)에서 눌림
    float pressX = layout.isBlack ? 1.3f : 0.8f;
    float pressY = layout.isBlack ? -0.35f : -0.5f;

    return glm::vec3(pressX, pressY, layout.z);
}

// 두 선분 사이 최소 거리 (손가락 겹침 진단용)
float segmentDistance(const glm::vec3& p1, const glm::vec3& q1, const glm::vec3& p2, const glm::vec3& q2) {
    const glm::vec3 d1 = q1 - p1, d2 = q2 - p2, r = p1 - p2;
    const float a = glm::dot(d1, d1), e = glm::dot(d2, d2), f = glm::dot(d2, r);
    float s = 0.0f, t = 0.0f;
    if (a <= 1e-8f && e <= 1e-8f) return glm::length(r);
    if (a <= 1e-8f) { t = std::clamp(f / e, 0.0f, 1.0f); }
    else {
        const float c = glm::dot(d1, r);
        if (e <= 1e-8f) { s = std::clamp(-c / a, 0.0f, 1.0f); }
        else {
            const float b = glm::dot(d1, d2), denom = a * e - b * b;
            s = denom > 1e-8f ? std::clamp((b * f - c * e) / denom, 0.0f, 1.0f) : 0.0f;
            t = (b * s + f) / e;
            if (t < 0.0f) { t = 0.0f; s = std::clamp(-c / a, 0.0f, 1.0f); }
            else if (t > 1.0f) { t = 1.0f; s = std::clamp((b - c) / a, 0.0f, 1.0f); }
        }
    }
    return glm::length((p1 + d1 * s) - (p2 + d2 * t));
}

// 손가락이 실제로 누르는 지점(고정 깊이 방식). 엄지는 뿌리(CMC)가 손목 쪽에 있어 짧으므로 건반 앞쪽(손목 쪽, 작은 X)을 누른다.
// 검은 건반은 예전 1.0 이 UE 검은 건반 앞 끝(1.076)보다 앞이라 빈 곳을 누르게 되므로, 앞 끝에서 0.5 cm 안쪽으로 옮긴다.
// 흰 건반은 UE 건반이 앞으로 2.6 cm 길어져(앞 끝 x 0) 0.6 / 0.3 / 0.1 을 비교했고 0.3(앞 끝에서 1.5 cm)이 가장 좋았다(52 -> 90%).
const float kThumbPressXWhite = 0.3f;
const float kThumbPressXBlack = kBlackKeyFrontX + 0.5f * kIkUnitPerCm;
glm::vec3 getFingerPressPosition(int pitch, int finger) {
    glm::vec3 p = getKeyPosition(pitch);
    if (finger == 1) p.x = getKeyLayout(pitch).isBlack ? kThumbPressXBlack : kThumbPressXWhite;
    return p;
}

// 전체 MIDI 노트 데이터를 담아둘 멤버 변수 (클래스 멤버로 선언)
std::vector<NoteEvent> parsedMidiData;

// 재생 루프 길이와 건반 표시 범위 (로드한 데이터에 맞춰 갱신됨)
float songLengthMs = 8000.0f;
int dataLowestPitch = 48;
int dataHighestPitch = 72;

// 01_Fingering 이 생성한 UE5 DataTable CSV (이 소스 파일 위치 기준 상대 경로)
const std::string kFingeringCsvPath =
    (std::filesystem::path(__FILE__).parent_path() /
     "../../01_Fingering/results/ue5/deb_clai_polyphonic_result_datatable.csv").lexically_normal().string();

// 로드한 노트들로 재생 길이와 음역을 계산
void updateSongInfo() {
    if (parsedMidiData.empty()) return;

    float endMs = 0.0f;
    int lo = 127, hi = 0;
    for (const auto& note : parsedMidiData) {
        endMs = std::max(endMs, note.time_ms + note.duration_ms);
        lo = std::min(lo, note.pitch);
        hi = std::max(hi, note.pitch);
    }
    songLengthMs = endMs + 500.0f; // 루프 직전에 손을 쉬는 여유

    // 88건반(A0~C8) 범위로 제한하고, 양 끝이 검은 건반이면 옆 흰 건반까지 넓혀 건반 모양을 마무리
    static const bool isBlackPc[12] = { false, true, false, true, false, false, true, false, true, false, true, false };
    lo = std::clamp(lo, 21, 108);
    hi = std::clamp(hi, 21, 108);
    if (isBlackPc[lo % 12]) lo--;
    if (isBlackPc[hi % 12]) hi++;
    dataLowestPitch = lo;
    dataHighestPitch = hi;
}

// 01_Fingering 의 UE5 DataTable CSV 를 읽어 parsedMidiData 를 채움
// 열 순서: Name,Pitch,StartMs,DurationMs,Hand,Role,Finger,Pressure,KeyDepth,IsBlack,WristPosNormalized,WristYawDeg,WristRollDeg,
//          KeyHoldMs,PedalDown,BoneName,FrameIndex,ReleaseFrameIndex  (c8d13d2 부터 TargetX/Y/ZMm, WristXMm 열 제거)
// (0부터 센 인덱스로 11 = WristYawDeg, 12 = WristRollDeg, 13 = KeyHoldMs)
bool loadFingeringCsv(const std::string& path) {
    std::ifstream file(path);
    if (!file.is_open()) {
        std::cerr << "[Fingering] Failed to open CSV: " << path << std::endl;
        return false;
    }

    std::string line;
    if (!getValidLine(file, line)) return false; // 헤더 스킵

    std::vector<NoteEvent> notes;
    int skipped = 0;
    while (getValidLine(file, line)) {
        if (!line.empty() && line.back() == '\r') line.pop_back();

        std::stringstream ss(line);
        std::vector<std::string> cols;
        std::string cell;
        while (std::getline(ss, cell, ',')) cols.push_back(cell);
        if (cols.size() < 14) { skipped++; continue; }

        try {
            NoteEvent note;
            note.pitch = std::stoi(cols[1]);
            note.time_ms = std::stof(cols[2]);
            note.duration_ms = std::stof(cols[3]);
            note.hand = (cols[4] == "Left") ? 0 : 1;
            note.finger = std::stoi(cols[6]);
            note.velocity = static_cast<int>(std::round(std::stof(cols[7]) * 127.0f));
            note.wrist_yaw_deg = std::stof(cols[11]);
            note.wrist_roll_deg = std::stof(cols[12]);
            note.key_hold_ms = std::stof(cols[13]);
            if (cols.size() > 18 && !cols[18].empty()) note.wrist_x_mm = std::stof(cols[18]);

            // 6음 이상 화음에서 운지 엔진이 손가락을 배정하지 못한 음(finger=0)은 제외
            if (note.finger < 1 || note.finger > 5) { skipped++; continue; }
            notes.push_back(note);
        }
        catch (const std::exception&) {
            skipped++;
        }
    }

    if (notes.empty()) {
        std::cerr << "[Fingering] No valid notes in CSV: " << path << std::endl;
        return false;
    }

    std::sort(notes.begin(), notes.end(), [](const NoteEvent& a, const NoteEvent& b) { return a.time_ms < b.time_ms; });
    parsedMidiData = std::move(notes);
    updateSongInfo();

    std::cout << "[Fingering] " << parsedMidiData.size() << " notes loaded (skipped " << skipped << "), length "
              << songLengthMs / 1000.0f << "s, keys " << dataLowestPitch << "~" << dataHighestPitch << std::endl;
    return true;
}

// 가짜 MIDI 파싱 데이터를 생성하는 초기화 함수 (10손가락 양손 버전)
void initMockMidiData() {
    parsedMidiData.clear();

    // duration_ms를 450.0f로 주어, 음과 음 사이에 살짝 손을 떼는(50ms) 디테일을 추가했습니다.

    // =================================================================
    // [파트 1] 양손 반음계(크로매틱) 상행 - 흰/검은 건반 12개 모두 연주 (0.0초 ~ 5.95초, 원본과 동일한 500ms 간격)
    // =================================================================

    // 🖐️ 오른손: C4 ~ B4 반음계 12음 상행, 손가락은 1~5번을 순환 사용
    {
        for (int i = 0; i < 12; i++) {
            int pitch = 60 + i; // C4(60) ~ B4(71)
            int finger = (i % 5) + 1; // 1,2,3,4,5 순환
            parsedMidiData.push_back({ i * 500.0f, pitch, 80, 450.0f, 1, finger });
        }
    }

    // 🤚 왼손: C3 ~ B3 반음계 12음 상행, 손가락은 5~1번을 순환 사용
    // 주의: 피아노에서 왼손은 새끼손가락(5번)이 가장 낮은 음을 칩니다!
    {
        for (int i = 0; i < 12; i++) {
            int pitch = 48 + i; // C3(48) ~ B3(59)
            int finger = 5 - (i % 5); // 5,4,3,2,1 순환
            parsedMidiData.push_back({ i * 500.0f, pitch, 80, 450.0f, 0, finger });
        }
    }


    // =================================================================
    // [파트 2] 양손 웅장한 C Major 화음 동시 타건 (6.0초 ~ 7.5초, 파트 1이 끝난 뒤 시작)
    // =================================================================

    // 🤚 왼손 C3, E3, G3 (새끼, 중지, 엄지)
    parsedMidiData.push_back({ 6000.0f, 48, 90, 1500.0f, 0, 5 });
    parsedMidiData.push_back({ 6000.0f, 52, 90, 1500.0f, 0, 3 });
    parsedMidiData.push_back({ 6000.0f, 55, 90, 1500.0f, 0, 1 });

    // 🖐️ 오른손 C4, E4, G4 (엄지, 중지, 새끼)
    parsedMidiData.push_back({ 6000.0f, 60, 90, 1500.0f, 1, 1 });
    parsedMidiData.push_back({ 6000.0f, 64, 90, 1500.0f, 1, 3 });
    parsedMidiData.push_back({ 6000.0f, 67, 90, 1500.0f, 1, 5 });

    // 모의 데이터는 페달이 없으므로 누르는 시간 = 소리 길이
    for (auto& note : parsedMidiData) note.key_hold_ms = note.duration_ms;

    songLengthMs = 8000.0f;
    dataLowestPitch = 48;
    dataHighestPitch = 72;
}

// 운지 CSV 를 우선 로드하고, 실패하면 모의 데이터로 대체
void initNoteData() {
    // PH_FINGERING_CSV 로 다른 운지법 CSV 를 줄 수 있다 (비교 실험용)
    const char* csvOverride = std::getenv("PH_FINGERING_CSV");
    if (!loadFingeringCsv(csvOverride ? std::string(csvOverride) : kFingeringCsvPath)) {
        std::cerr << "[Fingering] Falling back to mock MIDI data." << std::endl;
        initMockMidiData();
    }
}

// 2. 현재 시뮬레이션 시간에 맞춰 활성화된(눌려있는) 노트만 걸러내는 함수
std::vector<NoteEvent> getActiveNotesForCurrentTime(float currentTimeSec) {
    std::vector<NoteEvent> activeNotes;

    // 현재 시간을 밀리초(ms)로 변환 (곡 길이 단위로 반복)
    float currentTimeMs = std::fmod(currentTimeSec * 1000.0f, songLengthMs);

    for (const auto& note : parsedMidiData) {
        // 노트의 시작 시간 <= 현재 시간 < 건반 해제 시간(시작 + key_hold_ms)
        // 끝을 포함하면 같은 손가락의 앞 음 해제 시각 = 다음 음 시작 시각인 프레임에서 두 음이 동시에 눌린 것으로 판정됨
        if (currentTimeMs >= note.time_ms && currentTimeMs < (note.time_ms + note.key_hold_ms)) {
            activeNotes.push_back(note);
        }
    }

    return activeNotes;
}

// 지금 이후 lookMs 안에 시작하는 노트 (곡 끝에서 처음으로 넘어가는 반복은 보지 않는다)
std::vector<NoteEvent> getUpcomingNotes(float currentTimeSec, float lookMs) {
    std::vector<NoteEvent> upcoming;
    if (lookMs <= 0.0f) return upcoming;
    const float nowMs = std::fmod(currentTimeSec * 1000.0f, songLengthMs);
    auto it = std::upper_bound(parsedMidiData.begin(), parsedMidiData.end(), nowMs,
                               [](float t, const NoteEvent& n) { return t < n.time_ms; });   // 시간순 정렬되어 있다
    for (; it != parsedMidiData.end() && it->time_ms <= nowMs + lookMs; ++it) upcoming.push_back(*it);
    return upcoming;
}

class HelloTriangleApplication {
public:
    void run() {
        initWindow();
        //initFinger();
        initHand();
        initNoteData();
        initPianoKeyboard();
        initVulkan();
        if (std::getenv("PH_EXPORT_CSV")) {            // 환경 변수 PH_EXPORT_CSV 가 있을 때만 내보낸다
            exportJointAnglesCsv("ik_joints.csv", "ik_wrist.csv", "ik_joints_L.csv", "ik_wrist_L.csv");
            if (std::getenv("PH_EXPORT_ONLY")) {       // PH_EXPORT_ONLY 도 있으면 화면 루프 없이 바로 종료
                cleanup();
                return;
            }
        }
        mainLoop();
        cleanup();
    }

private:
    GLFWwindow* window;

    VkInstance instance;
    VkDebugUtilsMessengerEXT debugMessenger;
    VkSurfaceKHR surface;

    VkPhysicalDevice physicalDevice = VK_NULL_HANDLE;
    VkDevice device;

    VkQueue graphicsQueue;
    VkQueue presentQueue;

    VkSwapchainKHR swapChain;
    std::vector<VkImage> swapChainImages;
    VkFormat swapChainImageFormat;
    VkExtent2D swapChainExtent;
    std::vector<VkImageView> swapChainImageViews;
    std::vector<VkFramebuffer> swapChainFramebuffers;

    //depthImage, depthImageMemory;
    VkImage depthImage;
    VkDeviceMemory depthImageMemory;
    VkImageView depthImageView;

    VkRenderPass renderPass;

    VkDescriptorSetLayout descriptorSetLayout;
    VkPipelineLayout pipelineLayout;
    VkPipeline graphicsPipeline;
    VkPipeline pianoKeyPipeline;

    VkCommandPool commandPool;

    std::vector<Joint> joints;
	std::vector<Finger> hand;
    std::vector<Vertex> vertices;
    uint32_t pianoKeyVertexOffset = 0;
    uint32_t pianoKeyVertexCount = 0;

    uint32_t palmVertexOffset = 0;                   // 손바닥 윤곽선(손마다 7점 line strip)

    // 카메라가 따라갈 두 손목의 중간 Z (updateJacobianKinematics 에서 갱신)
    float wristCenterZ = 0.0f;

    // 손목 상태 [0] = 왼손, [1] = 오른손. 위치는 진짜 손목(hand_r) 위치(IK 단위), 회전은 도.
    bool wristInitialized = false;
    glm::vec3 wristTargetPos[2] = { glm::vec3(-kPalmUnits, 0.3f, -1.2f), glm::vec3(-kPalmUnits, 0.3f, 1.2f) };
    glm::vec3 wristPos[2] = {};
    float wristBlackBias[2] = {};                    // 검은 건반 보정도 위치처럼 유지해 음 사이 틈에 손목이 꺼지지 않게 함
    float wristYawTargetDeg[2] = {}, wristRollTargetDeg[2] = {};
    float wristYawDeg[2] = {}, wristRollDeg[2] = {};
    // 도달 범위 보정(PH_REACH_FIX): 손목 roll = 운지법 몫(fingerRollDeg) + 도달 몫(reachRollDeg). 높이 보정은 손목 목표 y 에 더한다.
    float fingerRollDeg[2] = {}, reachRollDeg[2] = {}, reachRollTargetDeg[2] = {};
    float reachDropY[2] = {};
    glm::mat3 wristRot[2] = { glm::mat3(1.0f), glm::mat3(1.0f) };

    // 손가락별 IK 풀이 횟수와 40회 안에 수렴하지 못한 횟수 (내보내기 통계용)
    long ikSolveCount[10] = {}, ikFailCount[10] = {};
    // 진단용: 직전 프레임의 손가락별 최종 목표(desired)와 IK가 실제로 추적한 보간 목표(smoothed)
    glm::vec3 diagDesired[10] = {}, diagSmoothed[10] = {};
    // 누르는 손가락의 이번 프레임 타건 지점, 음마다 고른 타건 깊이(x)를 뗄 때까지 고정해 두는 표
    glm::vec3 pressTarget[10] = {};
    std::map<uint64_t, float> lockedPressX;
    bool diagPressing[10] = {};
    long abdDiffFixCount = 0;   // 이웃 벌림 차이 제한이 고친 쌍 수 (PH_ABD_DIFF)

    VkBuffer vertexBuffer;
    VkDeviceMemory vertexBufferMemory;
    void* vertexBufferMapped; // 매 프레임 업데이트를 위해 매핑 유지

    std::vector<VkBuffer> uniformBuffers;
    std::vector<VkDeviceMemory> uniformBuffersMemory;
    std::vector<void*> uniformBuffersMapped;

    VkDescriptorPool descriptorPool;
    VkDescriptorSet computeDescriptorSet;
    std::vector<VkDescriptorSet> descriptorSets;

    std::vector<VkCommandBuffer> commandBuffers;

    std::vector<VkSemaphore> imageAvailableSemaphores;
    std::vector<VkSemaphore> renderFinishedSemaphores;
    std::vector<VkFence> inFlightFences;
    uint32_t currentFrame = 0;

    const float stiffness = 1024.0f;

    bool framebufferResized = false;

    void initWindow() {
        glfwInit();

        glfwWindowHint(GLFW_CLIENT_API, GLFW_NO_API);

        window = glfwCreateWindow(WIDTH, HEIGHT, "Vulkan", nullptr, nullptr);
        glfwSetWindowUserPointer(window, this);
        glfwSetFramebufferSizeCallback(window, framebufferResizeCallback);
    }

    static void framebufferResizeCallback(GLFWwindow* window, int width, int height) {
        auto app = reinterpret_cast<HelloTriangleApplication*>(glfwGetWindowUserPointer(window));
        app->framebufferResized = true;
    }
    void initFinger() {
        // 3개의 관절(뼈) 세팅 (예: 손바닥 기점 -> 마디1 -> 마디2 -> 손끝)
        joints.resize(4);

        // Root (손바닥/너클)
        joints[0].localPos = glm::vec3(0.0f, 0.0f, 0.0f);
        joints[0].angle = glm::vec3(0.0f);

        // 관절 1 (첫 번째 마디, 길이 2.0)
        joints[1].localPos = glm::vec3(1.0f, 0.0f, 0.0f);
        joints[1].angle = glm::vec3(0.0f);
        // 관절 2 (두 번째 마디, 길이 1.5)
        joints[2].localPos = glm::vec3(0.5f, 0.0f, 0.0f);
        joints[2].angle = glm::vec3(0.0f);

        // 끝점 (손가락 끝, 길이 1.0)
        joints[3].localPos = glm::vec3(0.25f, 0.0f, 0.0f);
        joints[3].angle = glm::vec3(0.0f);
        vertices.resize(8);
    }

    void initHand() {
        hand.resize(10); // 왼손 5개(0~4) + 오른손 5개(5~9)

        auto deg2rad = [](float flex, float ext, float abdMin, float abdMax, float twistMin, float twistMax) {
            return JointLimits{
                glm::vec2(glm::radians(-flex), glm::radians(ext)),
                glm::vec2(glm::radians(abdMin), glm::radians(abdMax)),
                glm::vec2(glm::radians(twistMin), glm::radians(twistMax))
            };
            };

        for (int h = 0; h < 2; h++) {
            for (int f = 0; f < 5; f++) {
                int i = h * 5 + f;
                hand[i].joints.resize(4);

                // 마디 길이: MetaHuman 손(SKM_MH_Hand_R) 실측 cm 를 IK 단위로 환산 (1 단위 = 5.11 cm, kIkUnitPerCm).
                // 각도만 UE 로 넘기므로 길이가 같아야 MetaHuman 손끝도 같은 건반에 닿는다.
                hand[i].joints[0].localPos = glm::vec3(0.0f, 0.0f, 0.0f);
                hand[i].joints[1].localPos = glm::vec3(kSegmentCm[f][0] * kIkUnitPerCm, 0.0f, 0.0f);
                hand[i].joints[2].localPos = glm::vec3(kSegmentCm[f][1] * kIkUnitPerCm, 0.0f, 0.0f);
                hand[i].joints[3].localPos = glm::vec3(kSegmentCm[f][2] * kIkUnitPerCm, 0.0f, 0.0f);

                for (int j = 0; j < 4; j++) {
                    hand[i].joints[j].angle = glm::vec3(0.0f);
                }

                // [핵심] 왼손과 오른손의 해부학적 대칭 Z 오프셋 (손목 중심 기준)
                // 왼손: 엄지(+0.4) -> 새끼(-0.8)
                float zOffsetsL[5] = { 0.4f, 0.1f, -0.2f, -0.5f, -0.8f };
                // 오른손: 엄지(-0.4) -> 새끼(+0.8)
                float zOffsetsR[5] = { -0.4f, -0.1f, 0.2f, 0.5f, 0.8f };

                float zOff = (h == 0) ? zOffsetsL[f] : zOffsetsR[f];
                (void)zOff; // 2026-11-30 부터 아래 실측 뿌리 위치(kRootCm)를 쓴다. 위 값은 기록용
                const float pinkySide = (h == 0) ? -1.0f : 1.0f;   // 새끼 쪽 z 방향 (오른손 +z, 왼손 -z)
                const glm::vec3 measuredRoot = glm::vec3(kRootCm[f][0] - (gUsePalm ? 0.0f : kRootCm[2][0]),
                                                         -kRootCm[f][2],
                                                         pinkySide * kRootCm[f][1]) * kIkUnitPerCm;
                for (int j = 0; j < 3; j++) hand[i].refFlexDeg[j] = kRefFlexDeg[f][j];
                hand[i].refAbdDeg = -pinkySide * kRefAbdDeg[f];   // IK abd + = +y 회전(-z 쪽): 오른손은 엄지 쪽, 왼손은 새끼 쪽

                if (f == 0) {
                    // [엄지] joints[0..2] = CMC / MCP / IP (MetaHuman thumb_01 / 02 / 03).
                    // CMC 젖힘 50 -> 15도, MCP 굽힘 110 -> 60도: 실제 엄지 범위(MCP 50~60도)로 좁힘. 넓게 두면 솔버가
                    // CMC 를 젖히고 MCP 를 90도 넘게 꺾는 갈고리 해를 쓴다 (대기 타겟 수정과 함께, 손끝 정확도는 변화 없음).
                    // CMC 젖힘 15 -> 25도 (12/2): 15도에서는 쉬는 엄지를 더 들 수 없어 스키닝 후 흰 건반에 파묻혔다
                    // (뼈대 최저점 중앙값 0.98 cm 에서 포화). MCP 한계가 60도라 갈고리 해는 다시 나오지 않았다(쉬는 MCP/IP 약 0도).
                    // twist(x축 회전)는 거울에서 방향이 뒤집히므로 왼손은 -15~0 (12/6 전에는 양손 0~15 라 왼손 엄지가 해부학적으로 반대로 비틀렸다).
                    // deb_clai 왼손 엄지: 1 cm 이상 30.9 -> 25.3%, 흰 건반 0.5 cm 이내 10.8 -> 44.7%, 검은 건반 32.0 -> 36.7%. 오른손 불변.
                    hand[i].joints[0].limits = (h == 1) ? deg2rad(50.0f, kThumbCmcExtDeg, -40.0f, 40.0f, 0.0f, 15.0f)
                                                        : deg2rad(50.0f, kThumbCmcExtDeg, -40.0f, 40.0f, -15.0f, 0.0f);
                    // MCP / IP 젖힘 15 -> 0도 (12/2): 솔버가 손끝만 맞추느라 MCP/IP 를 손등 쪽으로 젖혀(쉬는 프레임 70% 이상,
                    // 최대 -15도) UE 에서 엄지 관절이 역으로 꺾여 보였다. 젖힘이 필요하면 CMC 젖힘(kThumbCmcExtDeg)이 맡는다.
                    // deb_clai 오른손: 엄지 흰 건반 1 cm 이내 72.9 -> 76.9%, 미수렴 35.2 -> 37.4%.
                    hand[i].joints[1].limits = deg2rad(60.0f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f);
                    hand[i].joints[2].limits = deg2rad(32.0f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f); // IP(끝마디)는 요청대로 좁게 유지
                    hand[i].joints[3].limits = deg2rad(0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f);
                    // rootOffset 은 손 좌표계(손목 = 원점)에서 잰다. 손가락 뿌리 줄은 손목에서 손바닥 길이만큼 앞이고,
                    // 엄지 CMC 는 그 줄에서 kThumbRootBackCm 만큼 다시 손목 쪽이다.
                    hand[i].rootOffset = measuredRoot;
                    // 손허리뼈 기준 방향: 엄지 쪽으로 yaw(오른손은 +y 회전이 엄지 쪽 -z), 손바닥 쪽으로 pitch(-z 회전 = 아래), 맞섬 roll.
                    // roll 부호는 MCP 를 굽혔을 때 손끝이 새끼 쪽으로 가는 쪽으로 고른다.
                    const glm::mat4 yawPitch =
                        glm::rotate(glm::mat4(1.0f), glm::radians(pinkySide * kThumbMetaYawDeg), glm::vec3(0.0f, 1.0f, 0.0f)) *
                        glm::rotate(glm::mat4(1.0f), glm::radians(-kThumbMetaPitchDeg), glm::vec3(0.0f, 0.0f, 1.0f));
                    float bestRoll = kThumbMetaRollDeg, bestSide = -1e9f;
                    for (float sgn : { 1.0f, -1.0f }) {
                        const glm::mat4 b = yawPitch * glm::rotate(glm::mat4(1.0f), glm::radians(sgn * kThumbMetaRollDeg), glm::vec3(1.0f, 0.0f, 0.0f));
                        const glm::vec3 straight = glm::vec3(b * glm::vec4(1.0f, 0.0f, 0.0f, 0.0f));
                        const glm::vec3 bent = glm::vec3(b * glm::rotate(glm::mat4(1.0f), glm::radians(-30.0f), glm::vec3(0.0f, 0.0f, 1.0f)) * glm::vec4(1.0f, 0.0f, 0.0f, 0.0f));
                        const float side = (bent - straight).z * pinkySide;
                        if (side > bestSide) { bestSide = side; bestRoll = sgn * kThumbMetaRollDeg; }
                    }
                    hand[i].baseRot = yawPitch * glm::rotate(glm::mat4(1.0f), glm::radians(bestRoll), glm::vec3(1.0f, 0.0f, 0.0f));
                }
                else {
                    // [일반 손가락] 마찬가지로 신전 여유를 넓히고, DIP(joint2) 굽힘 범위를 좁힘.
                    // 검은 건반 대부분을 검지/약지(일반 손가락)가 담당하는데 외전(Y) 한계가
                    // ±20도로 너무 좁아 옆으로 충분히 못 뻗어 검은 건반을 못 맞추는 문제가 있었음
                    hand[i].joints[0].limits = deg2rad(90.0f, 20.0f, -35.0f, 35.0f, 0.0f, 0.0f);
                    hand[i].joints[1].limits = deg2rad(110.0f, 20.0f, 0.0f, 0.0f, 0.0f, 0.0f);
                    hand[i].joints[2].limits = deg2rad(32.0f, 15.0f, 0.0f, 0.0f, 0.0f, 0.0f);
                    hand[i].joints[3].limits = deg2rad(0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f);
                    hand[i].rootOffset = measuredRoot;
                }
            }
        }
        vertices.resize(80);
    }

    void initPianoKeyboard() {
        const int lowestPitch = dataLowestPitch;   // 로드한 데이터의 최저음 (updateSongInfo 에서 계산)
        const int highestPitch = dataHighestPitch; // 로드한 데이터의 최고음

        const float whiteKeyWidth = kWhiteKeyWidth; // getKeyLayout()과 반드시 동일해야 함
        const float whiteKeyGap = kWhiteKeyGap;
        const float blackKeyWidthRatio = 0.5f; // 실제 피아노 비율(흰 건반 대비 약 55%)에 가깝게

        const float whiteTopY = -0.5f; // getKeyPosition()의 흰 건반 pressY와 동일
        const float blackTopY = -0.35f; // getKeyPosition()의 검은 건반 pressY와 동일
        // 앞뒤 치수는 UE 피아노와 같은 상수(kWhiteKeyFrontX 등). addKeyQuad 는 두 x 사이를 채우기만 한다.
        const float whiteFrontX = kWhiteKeyFrontX, whiteBackX = kWhiteKeyBackX;
        const float blackFrontX = kBlackKeyFrontX, blackBackX = kBlackKeyBackX;

        const glm::vec3 whiteColor(0.9f, 0.9f, 0.9f);
        const glm::vec3 blackColor(0.05f, 0.05f, 0.05f);

        auto addKeyQuad = [&](float centerZ, float halfWidth, float frontX, float backX, float y, const glm::vec3& color) {
            glm::vec3 p0(frontX, y, centerZ - halfWidth);
            glm::vec3 p1(frontX, y, centerZ + halfWidth);
            glm::vec3 p2(backX, y, centerZ + halfWidth);
            glm::vec3 p3(backX, y, centerZ - halfWidth);

            // 사각형 하나를 삼각형 2개로 구성 (Triangle List)
            vertices.push_back({ p0, color });
            vertices.push_back({ p1, color });
            vertices.push_back({ p2, color });

            vertices.push_back({ p0, color });
            vertices.push_back({ p2, color });
            vertices.push_back({ p3, color });
            };

        pianoKeyVertexOffset = static_cast<uint32_t>(vertices.size());

        // 흰 건반을 먼저 깔고 검은 건반을 위에 얹는다 (깊이 테스트로 자연스럽게 겹쳐 보임)
        for (int pitch = lowestPitch; pitch <= highestPitch; pitch++) {
            KeyLayout layout = getKeyLayout(pitch);
            if (!layout.isBlack) {
                addKeyQuad(layout.z, (whiteKeyWidth - whiteKeyGap) * 0.5f, whiteFrontX, whiteBackX, whiteTopY, whiteColor);
            }
        }
        for (int pitch = lowestPitch; pitch <= highestPitch; pitch++) {
            KeyLayout layout = getKeyLayout(pitch);
            if (layout.isBlack) {
                addKeyQuad(layout.z, whiteKeyWidth * blackKeyWidthRatio * 0.5f, blackFrontX, blackBackX, blackTopY, blackColor);
            }
        }

        pianoKeyVertexCount = static_cast<uint32_t>(vertices.size()) - pianoKeyVertexOffset;

        // 손바닥 윤곽선 자리: 손목 -> 엄지 CMC -> 검지~소지 MCP -> 손목 (손마다 7점, 위치는 매 프레임 갱신)
        palmVertexOffset = static_cast<uint32_t>(vertices.size());
        vertices.resize(vertices.size() + 14, Vertex{ glm::vec3(0.0f), glm::vec3(0.75f) });
    }

    void initVulkan() {
        createInstance();
        setupDebugMessenger();
        createSurface();
        pickPhysicalDevice();
        createLogicalDevice();
        createSwapChain();
        createImageViews();
        createDepthResources();
        createRenderPass();
        createRenderDescriptorSetLayout();
        createGraphicsPipeline();
        createDynamicVertexBuffer();
        createFramebuffers();
        createCommandPool();
        createUniformBuffers();
        createDescriptorPool();
        createRenderDescriptorSets();
        createCommandBuffers();
        createSyncObjects();
    }

    void mainLoop() {
        while (!glfwWindowShouldClose(window)) {
            glfwPollEvents();
            drawFrame();
        }

        vkDeviceWaitIdle(device);
    }

    void cleanupSwapChain() {
        for (auto framebuffer : swapChainFramebuffers) {
            vkDestroyFramebuffer(device, framebuffer, nullptr);
        }

        for (auto imageView : swapChainImageViews) {
            vkDestroyImageView(device, imageView, nullptr);
        }

        vkDestroySwapchainKHR(device, swapChain, nullptr);
    }

    void cleanup() {
        cleanupSwapChain();

        vkDestroyPipeline(device, graphicsPipeline, nullptr);
        vkDestroyPipeline(device, pianoKeyPipeline, nullptr);
        vkDestroyPipelineLayout(device, pipelineLayout, nullptr);
        vkDestroyRenderPass(device, renderPass, nullptr);

        vkDestroyImageView(device, depthImageView, nullptr);
        vkDestroyImage(device, depthImage, nullptr);
        vkFreeMemory(device, depthImageMemory, nullptr);

        for (size_t i = 0; i < MAX_FRAMES_IN_FLIGHT; i++) {
            vkDestroyBuffer(device, uniformBuffers[i], nullptr);
            vkFreeMemory(device, uniformBuffersMemory[i], nullptr);
        }
        vkDestroyBuffer(device, vertexBuffer, nullptr);
        vkFreeMemory(device, vertexBufferMemory, nullptr);

        vkDestroyDescriptorPool(device, descriptorPool, nullptr);
        vkDestroyDescriptorSetLayout(device, descriptorSetLayout, nullptr);

        for (size_t i = 0; i < MAX_FRAMES_IN_FLIGHT; i++) {
            vkDestroySemaphore(device, imageAvailableSemaphores[i], nullptr);
            vkDestroyFence(device, inFlightFences[i], nullptr);
        }

        for (auto semaphore : renderFinishedSemaphores) {
            vkDestroySemaphore(device, semaphore, nullptr);
        }
        vkDestroyCommandPool(device, commandPool, nullptr);
        vkDestroyDevice(device, nullptr);

        if (enableValidationLayers) {
            DestroyDebugUtilsMessengerEXT(instance, debugMessenger, nullptr);
        }

        vkDestroySurfaceKHR(instance, surface, nullptr);
        vkDestroyInstance(instance, nullptr);

        glfwDestroyWindow(window);

        glfwTerminate();
    }

    void recreateSwapChain() {
        int width = 0, height = 0;
        glfwGetFramebufferSize(window, &width, &height);
        while (width == 0 || height == 0) {
            glfwGetFramebufferSize(window, &width, &height);
            glfwWaitEvents();
        }

        vkDeviceWaitIdle(device);

        cleanupSwapChain();

        createSwapChain();
        createImageViews();
        createFramebuffers();
    }

    void createInstance() {
        if (enableValidationLayers && !checkValidationLayerSupport()) {
            throw std::runtime_error("validation layers requested, but not available!");
        }

        VkApplicationInfo appInfo{};
        appInfo.sType = VK_STRUCTURE_TYPE_APPLICATION_INFO;
        appInfo.pApplicationName = "Hello Triangle";
        appInfo.applicationVersion = VK_MAKE_VERSION(1, 0, 0);
        appInfo.pEngineName = "No Engine";
        appInfo.engineVersion = VK_MAKE_VERSION(1, 0, 0);
        appInfo.apiVersion = VK_API_VERSION_1_0;

        VkInstanceCreateInfo createInfo{};
        createInfo.sType = VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO;
        createInfo.pApplicationInfo = &appInfo;

        auto extensions = getRequiredExtensions();
        createInfo.enabledExtensionCount = static_cast<uint32_t>(extensions.size());
        createInfo.ppEnabledExtensionNames = extensions.data();

        VkDebugUtilsMessengerCreateInfoEXT debugCreateInfo{};
        if (enableValidationLayers) {
            createInfo.enabledLayerCount = static_cast<uint32_t>(validationLayers.size());
            createInfo.ppEnabledLayerNames = validationLayers.data();

            populateDebugMessengerCreateInfo(debugCreateInfo);
            createInfo.pNext = (VkDebugUtilsMessengerCreateInfoEXT*)&debugCreateInfo;
        }
        else {
            createInfo.enabledLayerCount = 0;

            createInfo.pNext = nullptr;
        }

        if (vkCreateInstance(&createInfo, nullptr, &instance) != VK_SUCCESS) {
            throw std::runtime_error("failed to create instance!");
        }
    }

    void populateDebugMessengerCreateInfo(VkDebugUtilsMessengerCreateInfoEXT& createInfo) {
        createInfo = {};
        createInfo.sType = VK_STRUCTURE_TYPE_DEBUG_UTILS_MESSENGER_CREATE_INFO_EXT;
        createInfo.messageSeverity = VK_DEBUG_UTILS_MESSAGE_SEVERITY_VERBOSE_BIT_EXT | VK_DEBUG_UTILS_MESSAGE_SEVERITY_WARNING_BIT_EXT | VK_DEBUG_UTILS_MESSAGE_SEVERITY_ERROR_BIT_EXT;
        createInfo.messageType = VK_DEBUG_UTILS_MESSAGE_TYPE_GENERAL_BIT_EXT | VK_DEBUG_UTILS_MESSAGE_TYPE_VALIDATION_BIT_EXT | VK_DEBUG_UTILS_MESSAGE_TYPE_PERFORMANCE_BIT_EXT;
        createInfo.pfnUserCallback = debugCallback;
    }

    void setupDebugMessenger() {
        if (!enableValidationLayers) return;

        VkDebugUtilsMessengerCreateInfoEXT createInfo;
        populateDebugMessengerCreateInfo(createInfo);

        if (CreateDebugUtilsMessengerEXT(instance, &createInfo, nullptr, &debugMessenger) != VK_SUCCESS) {
            throw std::runtime_error("failed to set up debug messenger!");
        }
    }

    void createSurface() {
        if (glfwCreateWindowSurface(instance, window, nullptr, &surface) != VK_SUCCESS) {
            throw std::runtime_error("failed to create window surface!");
        }
    }

    void pickPhysicalDevice() {
        uint32_t deviceCount = 0;
        vkEnumeratePhysicalDevices(instance, &deviceCount, nullptr);

        if (deviceCount == 0) {
            throw std::runtime_error("failed to find GPUs with Vulkan support!");
        }

        std::vector<VkPhysicalDevice> devices(deviceCount);
        vkEnumeratePhysicalDevices(instance, &deviceCount, devices.data());

        for (const auto& device : devices) {
            if (isDeviceSuitable(device)) {
                physicalDevice = device;
                break;
            }
        }

        if (physicalDevice == VK_NULL_HANDLE) {
            throw std::runtime_error("failed to find a suitable GPU!");
        }
    }

    void createLogicalDevice() {
        QueueFamilyIndices indices = findQueueFamilies(physicalDevice);

        std::vector<VkDeviceQueueCreateInfo> queueCreateInfos;
        std::set<uint32_t> uniqueQueueFamilies = { indices.graphicsFamily.value(), indices.presentFamily.value() };

        float queuePriority = 1.0f;
        for (uint32_t queueFamily : uniqueQueueFamilies) {
            VkDeviceQueueCreateInfo queueCreateInfo{};
            queueCreateInfo.sType = VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO;
            queueCreateInfo.queueFamilyIndex = queueFamily;
            queueCreateInfo.queueCount = 1;
            queueCreateInfo.pQueuePriorities = &queuePriority;
            queueCreateInfos.push_back(queueCreateInfo);
        }

        VkPhysicalDeviceFeatures deviceFeatures{};

        VkDeviceCreateInfo createInfo{};
        createInfo.sType = VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO;

        createInfo.queueCreateInfoCount = static_cast<uint32_t>(queueCreateInfos.size());
        createInfo.pQueueCreateInfos = queueCreateInfos.data();

        createInfo.pEnabledFeatures = &deviceFeatures;

        createInfo.enabledExtensionCount = static_cast<uint32_t>(deviceExtensions.size());
        createInfo.ppEnabledExtensionNames = deviceExtensions.data();

        if (enableValidationLayers) {
            createInfo.enabledLayerCount = static_cast<uint32_t>(validationLayers.size());
            createInfo.ppEnabledLayerNames = validationLayers.data();
        }
        else {
            createInfo.enabledLayerCount = 0;
        }

        if (vkCreateDevice(physicalDevice, &createInfo, nullptr, &device) != VK_SUCCESS) {
            throw std::runtime_error("failed to create logical device!");
        }

        vkGetDeviceQueue(device, indices.graphicsFamily.value(), 0, &graphicsQueue);
        vkGetDeviceQueue(device, indices.presentFamily.value(), 0, &presentQueue);
    }

    void createSwapChain() {
        SwapChainSupportDetails swapChainSupport = querySwapChainSupport(physicalDevice);

        VkSurfaceFormatKHR surfaceFormat = chooseSwapSurfaceFormat(swapChainSupport.formats);
        VkPresentModeKHR presentMode = chooseSwapPresentMode(swapChainSupport.presentModes);
        VkExtent2D extent = chooseSwapExtent(swapChainSupport.capabilities);

        uint32_t imageCount = swapChainSupport.capabilities.minImageCount + 1;
        if (swapChainSupport.capabilities.maxImageCount > 0 && imageCount > swapChainSupport.capabilities.maxImageCount) {
            imageCount = swapChainSupport.capabilities.maxImageCount;
        }

        VkSwapchainCreateInfoKHR createInfo{};
        createInfo.sType = VK_STRUCTURE_TYPE_SWAPCHAIN_CREATE_INFO_KHR;
        createInfo.surface = surface;

        createInfo.minImageCount = imageCount;
        createInfo.imageFormat = surfaceFormat.format;
        createInfo.imageColorSpace = surfaceFormat.colorSpace;
        createInfo.imageExtent = extent;
        createInfo.imageArrayLayers = 1;
        createInfo.imageUsage = VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT;

        QueueFamilyIndices indices = findQueueFamilies(physicalDevice);
        uint32_t queueFamilyIndices[] = { indices.graphicsFamily.value(), indices.presentFamily.value() };

        if (indices.graphicsFamily != indices.presentFamily) {
            createInfo.imageSharingMode = VK_SHARING_MODE_CONCURRENT;
            createInfo.queueFamilyIndexCount = 2;
            createInfo.pQueueFamilyIndices = queueFamilyIndices;
        }
        else {
            createInfo.imageSharingMode = VK_SHARING_MODE_EXCLUSIVE;
        }

        createInfo.preTransform = swapChainSupport.capabilities.currentTransform;
        createInfo.compositeAlpha = VK_COMPOSITE_ALPHA_OPAQUE_BIT_KHR;
        createInfo.presentMode = presentMode;
        createInfo.clipped = VK_TRUE;

        if (vkCreateSwapchainKHR(device, &createInfo, nullptr, &swapChain) != VK_SUCCESS) {
            throw std::runtime_error("failed to create swap chain!");
        }

        vkGetSwapchainImagesKHR(device, swapChain, &imageCount, nullptr);
        swapChainImages.resize(imageCount);
        vkGetSwapchainImagesKHR(device, swapChain, &imageCount, swapChainImages.data());

        swapChainImageFormat = surfaceFormat.format;
        swapChainExtent = extent;
    }

    void createImageViews() {
        swapChainImageViews.resize(swapChainImages.size());

        for (size_t i = 0; i < swapChainImages.size(); i++) {
            VkImageViewCreateInfo createInfo{};
            createInfo.sType = VK_STRUCTURE_TYPE_IMAGE_VIEW_CREATE_INFO;
            createInfo.image = swapChainImages[i];
            createInfo.viewType = VK_IMAGE_VIEW_TYPE_2D;
            createInfo.format = swapChainImageFormat;
            createInfo.components.r = VK_COMPONENT_SWIZZLE_IDENTITY;
            createInfo.components.g = VK_COMPONENT_SWIZZLE_IDENTITY;
            createInfo.components.b = VK_COMPONENT_SWIZZLE_IDENTITY;
            createInfo.components.a = VK_COMPONENT_SWIZZLE_IDENTITY;
            createInfo.subresourceRange.aspectMask = VK_IMAGE_ASPECT_COLOR_BIT;
            createInfo.subresourceRange.baseMipLevel = 0;
            createInfo.subresourceRange.levelCount = 1;
            createInfo.subresourceRange.baseArrayLayer = 0;
            createInfo.subresourceRange.layerCount = 1;

            if (vkCreateImageView(device, &createInfo, nullptr, &swapChainImageViews[i]) != VK_SUCCESS) {
                throw std::runtime_error("failed to create image views!");
            }
        }
    }

    void createDepthResources() {
        VkFormat depthFormat = VK_FORMAT_D32_SFLOAT;

        // 1. 이미지 생성
        createImage(swapChainExtent.width, swapChainExtent.height, depthFormat,
            VK_IMAGE_TILING_OPTIMAL, VK_IMAGE_USAGE_DEPTH_STENCIL_ATTACHMENT_BIT,
            VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT, depthImage, depthImageMemory);

        // 2. 이미지 뷰 생성
        VkImageViewCreateInfo viewInfo{};
        viewInfo.sType = VK_STRUCTURE_TYPE_IMAGE_VIEW_CREATE_INFO;
        viewInfo.image = depthImage;
        viewInfo.viewType = VK_IMAGE_VIEW_TYPE_2D;
        viewInfo.format = depthFormat;
        viewInfo.subresourceRange.aspectMask = VK_IMAGE_ASPECT_DEPTH_BIT;
        viewInfo.subresourceRange.baseMipLevel = 0;
        viewInfo.subresourceRange.levelCount = 1;
        viewInfo.subresourceRange.baseArrayLayer = 0;
        viewInfo.subresourceRange.layerCount = 1;

        if (vkCreateImageView(device, &viewInfo, nullptr, &depthImageView) != VK_SUCCESS) {
            throw std::runtime_error("failed to create depth image view!");
        }
    }

    // 헬퍼 함수 (기존 createBuffer와 유사하게 이미지 생성용으로 구현 필요)
    void createImage(uint32_t width, uint32_t height, VkFormat format, VkImageTiling tiling,
        VkImageUsageFlags usage, VkMemoryPropertyFlags properties,
        VkImage& image, VkDeviceMemory& imageMemory) {
        VkImageCreateInfo imageInfo{};
        imageInfo.sType = VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO;
        imageInfo.imageType = VK_IMAGE_TYPE_2D;
        imageInfo.extent.width = width;
        imageInfo.extent.height = height;
        imageInfo.extent.depth = 1;
        imageInfo.mipLevels = 1;
        imageInfo.arrayLayers = 1;
        imageInfo.format = format;
        imageInfo.tiling = tiling;
        imageInfo.initialLayout = VK_IMAGE_LAYOUT_UNDEFINED;
        imageInfo.usage = usage;
        imageInfo.samples = VK_SAMPLE_COUNT_1_BIT;
        imageInfo.sharingMode = VK_SHARING_MODE_EXCLUSIVE;

        vkCreateImage(device, &imageInfo, nullptr, &image);

        VkMemoryRequirements memRequirements;
        vkGetImageMemoryRequirements(device, image, &memRequirements);

        VkMemoryAllocateInfo allocInfo{};
        allocInfo.sType = VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO;
        allocInfo.allocationSize = memRequirements.size;
        allocInfo.memoryTypeIndex = findMemoryType(memRequirements.memoryTypeBits, properties);

        vkAllocateMemory(device, &allocInfo, nullptr, &imageMemory);
        vkBindImageMemory(device, image, imageMemory, 0);
    }

    void createRenderPass() {
        VkAttachmentDescription colorAttachment{};
        colorAttachment.format = swapChainImageFormat;
        colorAttachment.samples = VK_SAMPLE_COUNT_1_BIT;
        colorAttachment.loadOp = VK_ATTACHMENT_LOAD_OP_CLEAR;
        colorAttachment.storeOp = VK_ATTACHMENT_STORE_OP_STORE;
        colorAttachment.stencilLoadOp = VK_ATTACHMENT_LOAD_OP_DONT_CARE;
        colorAttachment.stencilStoreOp = VK_ATTACHMENT_STORE_OP_DONT_CARE;
        colorAttachment.initialLayout = VK_IMAGE_LAYOUT_UNDEFINED;
        colorAttachment.finalLayout = VK_IMAGE_LAYOUT_PRESENT_SRC_KHR;

        VkAttachmentDescription depthAttachment{};
        depthAttachment.format = VK_FORMAT_D32_SFLOAT; // 선택한 포맷
        depthAttachment.samples = VK_SAMPLE_COUNT_1_BIT;
        depthAttachment.loadOp = VK_ATTACHMENT_LOAD_OP_CLEAR;  // 매 프레임 초기화
        depthAttachment.storeOp = VK_ATTACHMENT_STORE_OP_DONT_CARE;
        depthAttachment.stencilLoadOp = VK_ATTACHMENT_LOAD_OP_DONT_CARE;
        depthAttachment.stencilStoreOp = VK_ATTACHMENT_STORE_OP_DONT_CARE;
        depthAttachment.initialLayout = VK_IMAGE_LAYOUT_UNDEFINED;
        depthAttachment.finalLayout = VK_IMAGE_LAYOUT_DEPTH_STENCIL_ATTACHMENT_OPTIMAL;

        VkAttachmentReference colorAttachmentRef{};
        colorAttachmentRef.attachment = 0;
        colorAttachmentRef.layout = VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL;

        VkAttachmentReference depthAttachmentRef{};
        depthAttachmentRef.attachment = 1; // 0번은 Color, 1번은 Depth
        depthAttachmentRef.layout = VK_IMAGE_LAYOUT_DEPTH_STENCIL_ATTACHMENT_OPTIMAL;

        VkSubpassDescription subpass{};
        subpass.pipelineBindPoint = VK_PIPELINE_BIND_POINT_GRAPHICS;
        subpass.colorAttachmentCount = 1;
        subpass.pColorAttachments = &colorAttachmentRef;
        subpass.pDepthStencilAttachment = &depthAttachmentRef;

        VkSubpassDependency dependency{};
        dependency.srcSubpass = VK_SUBPASS_EXTERNAL;
        dependency.dstSubpass = 0;
        dependency.srcStageMask = VK_PIPELINE_STAGE_COLOR_ATTACHMENT_OUTPUT_BIT;
        dependency.srcAccessMask = 0;
        dependency.dstStageMask = VK_PIPELINE_STAGE_COLOR_ATTACHMENT_OUTPUT_BIT;
        dependency.dstAccessMask = VK_ACCESS_COLOR_ATTACHMENT_WRITE_BIT;

        std::array<VkAttachmentDescription, 2> attachments = { colorAttachment, depthAttachment };
        VkRenderPassCreateInfo renderPassInfo{};
        renderPassInfo.sType = VK_STRUCTURE_TYPE_RENDER_PASS_CREATE_INFO;
        renderPassInfo.attachmentCount = static_cast<uint32_t>(attachments.size());
        renderPassInfo.pAttachments = attachments.data();
        renderPassInfo.subpassCount = 1;
        renderPassInfo.pSubpasses = &subpass;
        renderPassInfo.dependencyCount = 1;
        renderPassInfo.pDependencies = &dependency;

        if (vkCreateRenderPass(device, &renderPassInfo, nullptr, &renderPass) != VK_SUCCESS) {
            throw std::runtime_error("failed to create render pass!");
        }
    }

    void createRenderDescriptorSetLayout() {
        VkDescriptorSetLayoutBinding uboLayoutBinding{};
        uboLayoutBinding.binding = 0;
        uboLayoutBinding.descriptorCount = 1;
        uboLayoutBinding.descriptorType = VK_DESCRIPTOR_TYPE_UNIFORM_BUFFER;
        uboLayoutBinding.pImmutableSamplers = nullptr;
        uboLayoutBinding.stageFlags = VK_SHADER_STAGE_VERTEX_BIT;

        VkDescriptorSetLayoutCreateInfo layoutInfo{};
        layoutInfo.sType = VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_CREATE_INFO;
        layoutInfo.bindingCount = 1;
        layoutInfo.pBindings = &uboLayoutBinding;

        if (vkCreateDescriptorSetLayout(device, &layoutInfo, nullptr, &descriptorSetLayout) != VK_SUCCESS) {
            throw std::runtime_error("failed to create render descriptor set layout!");
        }
    }

    void createGraphicsPipeline() {
        auto vertShaderCode = readFile("shaders/VertexShader.vert.spv");
        auto fragShaderCode = readFile("shaders/FragmentShader.frag.spv");

        VkShaderModule vertShaderModule = createShaderModule(vertShaderCode);
        VkShaderModule fragShaderModule = createShaderModule(fragShaderCode);

        VkPipelineShaderStageCreateInfo vertShaderStageInfo{};
        vertShaderStageInfo.sType = VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO;
        vertShaderStageInfo.stage = VK_SHADER_STAGE_VERTEX_BIT;
        vertShaderStageInfo.module = vertShaderModule;
        vertShaderStageInfo.pName = "main";

        VkPipelineShaderStageCreateInfo fragShaderStageInfo{};
        fragShaderStageInfo.sType = VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO;
        fragShaderStageInfo.stage = VK_SHADER_STAGE_FRAGMENT_BIT;
        fragShaderStageInfo.module = fragShaderModule;
        fragShaderStageInfo.pName = "main";

        VkPipelineShaderStageCreateInfo shaderStages[] = { vertShaderStageInfo, fragShaderStageInfo };

        VkPipelineVertexInputStateCreateInfo vertexInputInfo{};
        vertexInputInfo.sType = VK_STRUCTURE_TYPE_PIPELINE_VERTEX_INPUT_STATE_CREATE_INFO;

        VkVertexInputBindingDescription bindingDescription{};
        bindingDescription.binding = 0;
        bindingDescription.stride = sizeof(Vertex);
        bindingDescription.inputRate = VK_VERTEX_INPUT_RATE_VERTEX;

        std::array<VkVertexInputAttributeDescription, 2> attributeDescriptions{};
        // Location 0: Position
        attributeDescriptions[0].binding = 0;
        attributeDescriptions[0].location = 0;
        attributeDescriptions[0].format = VK_FORMAT_R32G32B32_SFLOAT;
        attributeDescriptions[0].offset = offsetof(Vertex, pos);
        // Location 1: Color
        attributeDescriptions[1].binding = 0;
        attributeDescriptions[1].location = 1;
        attributeDescriptions[1].format = VK_FORMAT_R32G32B32_SFLOAT;
        attributeDescriptions[1].offset = offsetof(Vertex, color);

        vertexInputInfo.vertexBindingDescriptionCount = 1;
        vertexInputInfo.pVertexBindingDescriptions = &bindingDescription;
        vertexInputInfo.vertexAttributeDescriptionCount = static_cast<uint32_t>(attributeDescriptions.size());
        vertexInputInfo.pVertexAttributeDescriptions = attributeDescriptions.data();

        VkPipelineInputAssemblyStateCreateInfo inputAssembly{};
        inputAssembly.sType = VK_STRUCTURE_TYPE_PIPELINE_INPUT_ASSEMBLY_STATE_CREATE_INFO;
        inputAssembly.topology = VK_PRIMITIVE_TOPOLOGY_LINE_STRIP;
        inputAssembly.primitiveRestartEnable = VK_FALSE;

        VkPipelineViewportStateCreateInfo viewportState{};
        viewportState.sType = VK_STRUCTURE_TYPE_PIPELINE_VIEWPORT_STATE_CREATE_INFO;
        viewportState.viewportCount = 1;
        viewportState.scissorCount = 1;

        VkPipelineRasterizationStateCreateInfo rasterizer{};
        rasterizer.sType = VK_STRUCTURE_TYPE_PIPELINE_RASTERIZATION_STATE_CREATE_INFO;
        rasterizer.depthClampEnable = VK_FALSE;
        rasterizer.rasterizerDiscardEnable = VK_FALSE;
        rasterizer.polygonMode = VK_POLYGON_MODE_FILL;
        rasterizer.lineWidth = 1.0f;
        rasterizer.cullMode = VK_CULL_MODE_BACK_BIT;
        rasterizer.frontFace = VK_FRONT_FACE_CLOCKWISE;
        rasterizer.depthBiasEnable = VK_FALSE;

        VkPipelineDepthStencilStateCreateInfo depthStencil{};
        depthStencil.sType = VK_STRUCTURE_TYPE_PIPELINE_DEPTH_STENCIL_STATE_CREATE_INFO;
        depthStencil.depthTestEnable = VK_TRUE;
        depthStencil.depthWriteEnable = VK_TRUE;
        depthStencil.depthCompareOp = VK_COMPARE_OP_LESS; // 앞의 것만 통과
        depthStencil.depthBoundsTestEnable = VK_FALSE;
        depthStencil.stencilTestEnable = VK_FALSE;

        VkPipelineMultisampleStateCreateInfo multisampling{};
        multisampling.sType = VK_STRUCTURE_TYPE_PIPELINE_MULTISAMPLE_STATE_CREATE_INFO;
        multisampling.sampleShadingEnable = VK_FALSE;
        multisampling.rasterizationSamples = VK_SAMPLE_COUNT_1_BIT;

        VkPipelineColorBlendAttachmentState colorBlendAttachment{};
        colorBlendAttachment.colorWriteMask = VK_COLOR_COMPONENT_R_BIT | VK_COLOR_COMPONENT_G_BIT | VK_COLOR_COMPONENT_B_BIT | VK_COLOR_COMPONENT_A_BIT;
        colorBlendAttachment.blendEnable = VK_FALSE;

        VkPipelineColorBlendStateCreateInfo colorBlending{};
        colorBlending.sType = VK_STRUCTURE_TYPE_PIPELINE_COLOR_BLEND_STATE_CREATE_INFO;
        colorBlending.logicOpEnable = VK_FALSE;
        colorBlending.logicOp = VK_LOGIC_OP_COPY;
        colorBlending.attachmentCount = 1;
        colorBlending.pAttachments = &colorBlendAttachment;
        colorBlending.blendConstants[0] = 0.0f;
        colorBlending.blendConstants[1] = 0.0f;
        colorBlending.blendConstants[2] = 0.0f;
        colorBlending.blendConstants[3] = 0.0f;

        std::vector<VkDynamicState> dynamicStates = {
            VK_DYNAMIC_STATE_VIEWPORT,
            VK_DYNAMIC_STATE_SCISSOR
        };
        VkPipelineDynamicStateCreateInfo dynamicState{};
        dynamicState.sType = VK_STRUCTURE_TYPE_PIPELINE_DYNAMIC_STATE_CREATE_INFO;
        dynamicState.dynamicStateCount = static_cast<uint32_t>(dynamicStates.size());
        dynamicState.pDynamicStates = dynamicStates.data();

        VkPipelineLayoutCreateInfo pipelineLayoutInfo{};
        pipelineLayoutInfo.sType = VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO;
        pipelineLayoutInfo.setLayoutCount = 1;
        pipelineLayoutInfo.pSetLayouts = &descriptorSetLayout;

        if (vkCreatePipelineLayout(device, &pipelineLayoutInfo, nullptr, &pipelineLayout) != VK_SUCCESS) {
            throw std::runtime_error("failed to create pipeline layout!");
        }

        VkGraphicsPipelineCreateInfo pipelineInfo{};
        pipelineInfo.sType = VK_STRUCTURE_TYPE_GRAPHICS_PIPELINE_CREATE_INFO;
        pipelineInfo.stageCount = 2;
        pipelineInfo.pStages = shaderStages;
        pipelineInfo.pVertexInputState = &vertexInputInfo;
        pipelineInfo.pInputAssemblyState = &inputAssembly;
        pipelineInfo.pViewportState = &viewportState;
        pipelineInfo.pRasterizationState = &rasterizer;
        pipelineInfo.pDepthStencilState = &depthStencil;
        pipelineInfo.pMultisampleState = &multisampling;
        pipelineInfo.pColorBlendState = &colorBlending;
        pipelineInfo.pDynamicState = &dynamicState;
        pipelineInfo.layout = pipelineLayout;
        pipelineInfo.renderPass = renderPass;
        pipelineInfo.subpass = 0;
        pipelineInfo.basePipelineHandle = VK_NULL_HANDLE;

        if (vkCreateGraphicsPipelines(device, VK_NULL_HANDLE, 1, &pipelineInfo, nullptr, &graphicsPipeline) != VK_SUCCESS) {
            throw std::runtime_error("failed to create graphics pipeline!");
        }

        // 피아노 건반용 파이프라인: 선(Line) 대신 채워진 삼각형으로 렌더링
        VkPipelineInputAssemblyStateCreateInfo keyInputAssembly = inputAssembly;
        keyInputAssembly.topology = VK_PRIMITIVE_TOPOLOGY_TRIANGLE_LIST;

        VkPipelineRasterizationStateCreateInfo keyRasterizer = rasterizer;
        keyRasterizer.cullMode = VK_CULL_MODE_NONE; // 와인딩 순서와 무관하게 항상 보이도록

        VkGraphicsPipelineCreateInfo keyPipelineInfo = pipelineInfo;
        keyPipelineInfo.pInputAssemblyState = &keyInputAssembly;
        keyPipelineInfo.pRasterizationState = &keyRasterizer;

        if (vkCreateGraphicsPipelines(device, VK_NULL_HANDLE, 1, &keyPipelineInfo, nullptr, &pianoKeyPipeline) != VK_SUCCESS) {
            throw std::runtime_error("failed to create piano key pipeline!");
        }

        vkDestroyShaderModule(device, fragShaderModule, nullptr);
        vkDestroyShaderModule(device, vertShaderModule, nullptr);
    }

    void createFramebuffers() {
        swapChainFramebuffers.resize(swapChainImageViews.size());

        for (size_t i = 0; i < swapChainImageViews.size(); i++) {
            std::array<VkImageView, 2> attachments = {
                swapChainImageViews[i],
                depthImageView
            };

            VkFramebufferCreateInfo framebufferInfo{};
            framebufferInfo.sType = VK_STRUCTURE_TYPE_FRAMEBUFFER_CREATE_INFO;
            framebufferInfo.renderPass = renderPass;
            framebufferInfo.attachmentCount = static_cast<uint32_t>(attachments.size());
            framebufferInfo.pAttachments = attachments.data();
            framebufferInfo.width = swapChainExtent.width;
            framebufferInfo.height = swapChainExtent.height;
            framebufferInfo.layers = 1;

            if (vkCreateFramebuffer(device, &framebufferInfo, nullptr, &swapChainFramebuffers[i]) != VK_SUCCESS) {
                throw std::runtime_error("failed to create framebuffer!");
            }
        }
    }

    void createDynamicVertexBuffer() {
        VkDeviceSize bufferSize = sizeof(Vertex) * vertices.size();

        // 매 프레임 CPU에서 데이터를 덮어씌워야 하므로 HOST_VISIBLE | HOST_COHERENT 사용
        createBuffer(bufferSize, VK_BUFFER_USAGE_VERTEX_BUFFER_BIT,
            VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT,
            vertexBuffer, vertexBufferMemory);

        vkMapMemory(device, vertexBufferMemory, 0, bufferSize, 0, &vertexBufferMapped);
    }

    void createCommandPool() {
        QueueFamilyIndices queueFamilyIndices = findQueueFamilies(physicalDevice);

        VkCommandPoolCreateInfo poolInfo{};
        poolInfo.sType = VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO;
        poolInfo.flags = VK_COMMAND_POOL_CREATE_RESET_COMMAND_BUFFER_BIT;
        poolInfo.queueFamilyIndex = queueFamilyIndices.graphicsFamily.value();

        if (vkCreateCommandPool(device, &poolInfo, nullptr, &commandPool) != VK_SUCCESS) {
            throw std::runtime_error("failed to create graphics command pool!");
        }
    }

    void createUniformBuffers() {
        VkDeviceSize bufferSize = sizeof(UniformBufferObject);

        uniformBuffers.resize(MAX_FRAMES_IN_FLIGHT);
        uniformBuffersMemory.resize(MAX_FRAMES_IN_FLIGHT);
        uniformBuffersMapped.resize(MAX_FRAMES_IN_FLIGHT);

        for (size_t i = 0; i < MAX_FRAMES_IN_FLIGHT; i++) {
            createBuffer(bufferSize, VK_BUFFER_USAGE_UNIFORM_BUFFER_BIT, VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT, uniformBuffers[i], uniformBuffersMemory[i]);

            vkMapMemory(device, uniformBuffersMemory[i], 0, bufferSize, 0, &uniformBuffersMapped[i]);
        }
    }

    void createDescriptorPool() {
        std::array<VkDescriptorPoolSize, 1> poolSizes{};
        poolSizes[0].type = VK_DESCRIPTOR_TYPE_UNIFORM_BUFFER;
        poolSizes[0].descriptorCount = static_cast<uint32_t>(MAX_FRAMES_IN_FLIGHT);

        VkDescriptorPoolCreateInfo poolInfo{};
        poolInfo.sType = VK_STRUCTURE_TYPE_DESCRIPTOR_POOL_CREATE_INFO;
        poolInfo.poolSizeCount = static_cast<uint32_t>(poolSizes.size());
        poolInfo.pPoolSizes = poolSizes.data();

        poolInfo.maxSets = static_cast<uint32_t>(MAX_FRAMES_IN_FLIGHT) + 1;

        if (vkCreateDescriptorPool(device, &poolInfo, nullptr, &descriptorPool) != VK_SUCCESS) {
            throw std::runtime_error("failed to create descriptor pool!");
        }
    }

    void createRenderDescriptorSets() {
        std::vector<VkDescriptorSetLayout> layouts(MAX_FRAMES_IN_FLIGHT, descriptorSetLayout);
        VkDescriptorSetAllocateInfo allocInfo{};
        allocInfo.sType = VK_STRUCTURE_TYPE_DESCRIPTOR_SET_ALLOCATE_INFO;
        allocInfo.descriptorPool = descriptorPool;
        allocInfo.descriptorSetCount = static_cast<uint32_t>(MAX_FRAMES_IN_FLIGHT);
        allocInfo.pSetLayouts = layouts.data();

        descriptorSets.resize(MAX_FRAMES_IN_FLIGHT);
        if (vkAllocateDescriptorSets(device, &allocInfo, descriptorSets.data()) != VK_SUCCESS) {
            throw std::runtime_error("failed to allocate descriptor sets!");
        }

        for (size_t i = 0; i < MAX_FRAMES_IN_FLIGHT; i++) {
            VkDescriptorBufferInfo bufferInfo{};
            bufferInfo.buffer = uniformBuffers[i];
            bufferInfo.offset = 0;
            bufferInfo.range = sizeof(UniformBufferObject);

            std::array<VkWriteDescriptorSet, 1> descriptorWrites{};
            descriptorWrites[0].sType = VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET;
            descriptorWrites[0].dstSet = descriptorSets[i];
            descriptorWrites[0].dstBinding = 0;
            descriptorWrites[0].dstArrayElement = 0;
            descriptorWrites[0].descriptorType = VK_DESCRIPTOR_TYPE_UNIFORM_BUFFER;
            descriptorWrites[0].descriptorCount = 1;
            descriptorWrites[0].pBufferInfo = &bufferInfo;

            vkUpdateDescriptorSets(device, static_cast<uint32_t>(descriptorWrites.size()), descriptorWrites.data(), 0, nullptr);
        }
    }

    void createBuffer(VkDeviceSize size, VkBufferUsageFlags usage, VkMemoryPropertyFlags properties, VkBuffer& buffer, VkDeviceMemory& bufferMemory) {
        VkBufferCreateInfo bufferInfo{};
        bufferInfo.sType = VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO;
        bufferInfo.size = size;
        bufferInfo.usage = usage;
        bufferInfo.sharingMode = VK_SHARING_MODE_EXCLUSIVE;

        if (vkCreateBuffer(device, &bufferInfo, nullptr, &buffer) != VK_SUCCESS) {
            throw std::runtime_error("failed to create buffer!");
        }

        VkMemoryRequirements memRequirements;
        vkGetBufferMemoryRequirements(device, buffer, &memRequirements);

        VkMemoryAllocateInfo allocInfo{};
        allocInfo.sType = VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO;
        allocInfo.allocationSize = memRequirements.size;
        allocInfo.memoryTypeIndex = findMemoryType(memRequirements.memoryTypeBits, properties);

        if (vkAllocateMemory(device, &allocInfo, nullptr, &bufferMemory) != VK_SUCCESS) {
            throw std::runtime_error("failed to allocate buffer memory!");
        }

        vkBindBufferMemory(device, buffer, bufferMemory, 0);
    }

    void copyBuffer(VkBuffer srcBuffer, VkBuffer dstBuffer, VkDeviceSize size) {
        VkCommandBufferAllocateInfo allocInfo{};
        allocInfo.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO;
        allocInfo.level = VK_COMMAND_BUFFER_LEVEL_PRIMARY;
        allocInfo.commandPool = commandPool;
        allocInfo.commandBufferCount = 1;

        VkCommandBuffer commandBuffer;
        vkAllocateCommandBuffers(device, &allocInfo, &commandBuffer);

        VkCommandBufferBeginInfo beginInfo{};
        beginInfo.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO;
        beginInfo.flags = VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT;

        vkBeginCommandBuffer(commandBuffer, &beginInfo);

        VkBufferCopy copyRegion{};
        copyRegion.size = size;
        vkCmdCopyBuffer(commandBuffer, srcBuffer, dstBuffer, 1, &copyRegion);

        vkEndCommandBuffer(commandBuffer);

        VkSubmitInfo submitInfo{};
        submitInfo.sType = VK_STRUCTURE_TYPE_SUBMIT_INFO;
        submitInfo.commandBufferCount = 1;
        submitInfo.pCommandBuffers = &commandBuffer;

        vkQueueSubmit(graphicsQueue, 1, &submitInfo, VK_NULL_HANDLE);
        vkQueueWaitIdle(graphicsQueue);

        vkFreeCommandBuffers(device, commandPool, 1, &commandBuffer);
    }

    uint32_t findMemoryType(uint32_t typeFilter, VkMemoryPropertyFlags properties) {
        VkPhysicalDeviceMemoryProperties memProperties;
        vkGetPhysicalDeviceMemoryProperties(physicalDevice, &memProperties);

        for (uint32_t i = 0; i < memProperties.memoryTypeCount; i++) {
            if ((typeFilter & (1 << i)) && (memProperties.memoryTypes[i].propertyFlags & properties) == properties) {
                return i;
            }
        }

        throw std::runtime_error("failed to find suitable memory type!");
    }

    void createCommandBuffers() {
        commandBuffers.resize(MAX_FRAMES_IN_FLIGHT);

        VkCommandBufferAllocateInfo allocInfo{};
        allocInfo.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO;
        allocInfo.commandPool = commandPool;
        allocInfo.level = VK_COMMAND_BUFFER_LEVEL_PRIMARY;
        allocInfo.commandBufferCount = (uint32_t)commandBuffers.size();

        if (vkAllocateCommandBuffers(device, &allocInfo, commandBuffers.data()) != VK_SUCCESS) {
            throw std::runtime_error("failed to allocate command buffers!");
        }
    }

    void recordCommandBuffer(VkCommandBuffer commandBuffer, uint32_t imageIndex) {
        VkCommandBufferBeginInfo beginInfo{};
        beginInfo.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO;

        if (vkBeginCommandBuffer(commandBuffer, &beginInfo) != VK_SUCCESS) {
            throw std::runtime_error("failed to begin recording command buffer!");
        }

        VkRenderPassBeginInfo renderPassInfo{};
        renderPassInfo.sType = VK_STRUCTURE_TYPE_RENDER_PASS_BEGIN_INFO;
        renderPassInfo.renderPass = renderPass;
        renderPassInfo.framebuffer = swapChainFramebuffers[imageIndex];
        renderPassInfo.renderArea.offset = { 0, 0 };
        renderPassInfo.renderArea.extent = swapChainExtent;

        //VkClearValue clearColor = { {{0.0f, 0.0f, 0.0f, 1.0f}} };
        std::array<VkClearValue, 2> clearValues{};
        clearValues[0].color = { {0.0f, 0.0f, 0.0f, 1.0f} };
        clearValues[1].depthStencil = { 1.0f, 0 }; // 깊이 최대값(1.0)으로 초기화

        renderPassInfo.clearValueCount = static_cast<uint32_t>(clearValues.size());
        renderPassInfo.pClearValues = clearValues.data();

        vkCmdBeginRenderPass(commandBuffer, &renderPassInfo, VK_SUBPASS_CONTENTS_INLINE);

        VkViewport viewport{};
        viewport.x = 0.0f;
        viewport.y = 0.0f;
        viewport.width = (float)swapChainExtent.width;
        viewport.height = (float)swapChainExtent.height;
        viewport.minDepth = 0.0f;
        viewport.maxDepth = 1.0f;
        vkCmdSetViewport(commandBuffer, 0, 1, &viewport);

        VkRect2D scissor{};
        scissor.offset = { 0, 0 };
        scissor.extent = swapChainExtent;
        vkCmdSetScissor(commandBuffer, 0, 1, &scissor);

        VkBuffer vertexBuffers[] = { vertexBuffer };
        VkDeviceSize offsets[] = { 0 };
        vkCmdBindVertexBuffers(commandBuffer, 0, 1, vertexBuffers, offsets);

        // Descriptor set 바인딩 (MVP 매트릭스용)
        vkCmdBindDescriptorSets(commandBuffer, VK_PIPELINE_BIND_POINT_GRAPHICS, pipelineLayout, 0, 1, &descriptorSets[currentFrame], 0, nullptr);

        // 0. 피아노 건반(흰/검은 건반) 그리기
        vkCmdBindPipeline(commandBuffer, VK_PIPELINE_BIND_POINT_GRAPHICS, pianoKeyPipeline);
        vkCmdDraw(commandBuffer, pianoKeyVertexCount, 1, pianoKeyVertexOffset, 0);

        vkCmdBindPipeline(commandBuffer, VK_PIPELINE_BIND_POINT_GRAPHICS, graphicsPipeline);

        // 1. 손가락 10개 그리기 (각 4개의 정점 선으로 연결)
        for (int i = 0; i < 10; i++) {
            vkCmdDraw(commandBuffer, 4, 1, i * 4, 0);
        }

        // 1-1. 손바닥 윤곽선 2개
        for (int h = 0; h < 2; h++) {
            vkCmdDraw(commandBuffer, 7, 1, palmVertexOffset + h * 7, 0);
        }

        // 2. 타겟 십자선 10개 그리기 (손가락 개수만큼 타겟 렌더링)
        for (int i = 0; i < 10; i++) {
            uint32_t targetBaseIndex = 40 + (i * 4);
            vkCmdDraw(commandBuffer, 2, 1, targetBaseIndex, 0);     // 가로선
            vkCmdDraw(commandBuffer, 2, 1, targetBaseIndex + 2, 0); // 세로선
        }

        vkCmdEndRenderPass(commandBuffer);
        if (vkEndCommandBuffer(commandBuffer) != VK_SUCCESS) {
            throw std::runtime_error("failed to record command buffer!");
        }
    }

    void createSyncObjects() {
        uint32_t imageCount = static_cast<uint32_t>(swapChainImages.size());

        imageAvailableSemaphores.resize(MAX_FRAMES_IN_FLIGHT);
        renderFinishedSemaphores.resize(imageCount);
        inFlightFences.resize(MAX_FRAMES_IN_FLIGHT);

        VkSemaphoreCreateInfo semaphoreInfo{};
        semaphoreInfo.sType = VK_STRUCTURE_TYPE_SEMAPHORE_CREATE_INFO;

        VkFenceCreateInfo fenceInfo{};
        fenceInfo.sType = VK_STRUCTURE_TYPE_FENCE_CREATE_INFO;
        fenceInfo.flags = VK_FENCE_CREATE_SIGNALED_BIT;

        // Acquire용 세마포어와 Fence 생성
        for (size_t i = 0; i < MAX_FRAMES_IN_FLIGHT; i++) {
            vkCreateSemaphore(device, &semaphoreInfo, nullptr, &imageAvailableSemaphores[i]);
            vkCreateFence(device, &fenceInfo, nullptr, &inFlightFences[i]);
        }

        // RenderFinished용 세마포어 생성 (이미지당 1개)
        for (size_t i = 0; i < imageCount; i++) {
            vkCreateSemaphore(device, &semaphoreInfo, nullptr, &renderFinishedSemaphores[i]);
        }
    }

    void updateUniformBuffer(uint32_t currentImage, float time) {
        // static auto startTime = std::chrono::high_resolution_clock::now();
        // 
        // auto currentTime = std::chrono::high_resolution_clock::now();
        // float time = std::chrono::duration<float, std::chrono::seconds::period>(currentTime - startTime).count();

        UniformBufferObject ubo{};
        //ubo.model = glm::rotate(glm::mat4(1.0f), time * glm::radians(90.0f), glm::vec3(0.0f, 0.0f, 1.0f));
        ubo.model = glm::mat4(1.0f);
        //ubo.view = glm::lookAt(glm::vec3(0.0f, 0.0f, -4.0f), glm::vec3(0.0f, 0.0f, 0.0f), glm::vec3(0.0f, 1.0f, 0.0f));
        // 카메라가 오른손 중심(손목 + 손가락 관절 평균)을 바라보며 그 주위를 공전한다.
        // 손 중심은 도약할 때 화면이 덜 흔들리도록 한 번 더 부드럽게 보간한다.
        glm::vec3 handCenter = wristPos[1];
        for (int f = 0; f < 5; f++)
            for (int j = 0; j < 4; j++) handCenter += hand[5 + f].joints[j].pos;
        handCenter /= 21.0f;
        static float lastCamTime = time;
        static glm::vec3 camCenter = handCenter;
        float camDt = glm::clamp(time - lastCamTime, 0.0f, 0.1f);
        lastCamTime = time;
        const float cameraFollowRate = 3.0f;
        camCenter = glm::mix(camCenter, handCenter, 1.0f - std::exp(-cameraFollowRate * camDt));

        const float orbitRadius = 3.5f;                          // 손 중심에서 수평 거리 (IK 단위, 약 18 cm)
        const float orbitHeight = 2.0f;                          // 손 중심보다 위
        const float orbitSpeed = glm::radians(30.0f);            // 초당 30도 -> 12초에 한 바퀴
        const float orbitAngle = time * orbitSpeed;
        const glm::vec3 eye = camCenter + glm::vec3(-std::cos(orbitAngle) * orbitRadius, orbitHeight,
                                                    std::sin(orbitAngle) * orbitRadius);   // 0도 = 손 뒤(X-)에서 시작
        ubo.view = glm::lookAt(eye, camCenter, glm::vec3(0.0f, 1.0f, 0.0f));
        //float camRadius = 3.5f;
        //float camX = 1.0f + sin(time * 0.5f) * camRadius;
        //float camZ = cos(time * 0.5f) * camRadius;
        //ubo.view = glm::lookAt(
        //    glm::vec3(camX, 2.0f, camZ),   // 카메라 위치 (원운동)
        //    glm::vec3(1.0f, 0.0f, 0.0f),   // 바라보는 곳
        //    glm::vec3(0.0f, 1.0f, 0.0f)    // 위쪽 방향
        //);
        ubo.proj = glm::perspective(glm::radians(45.0f), swapChainExtent.width / (float)swapChainExtent.height, 0.1f, 20.0f); // 공전 중 건반 끝이 잘리지 않게 far 확대
        ubo.proj[1][1] *= -1;

        memcpy(uniformBuffersMapped[currentImage], &ubo, sizeof(ubo));
    }

    void updateFABRIKinematics(float time) {
        // 1. 초기 위치 설정 (최초 1회만 실행하여 NaN 오류 방지)
        static bool initialized = false;
        if (!initialized) {
            vertices[0].pos = glm::vec3(0.0f, 0.0f, 0.0f);  // Root
            vertices[1].pos = glm::vec3(1.0f, 0.0f, 0.0f);  // Joint 1 (1.0)
            vertices[2].pos = glm::vec3(1.5f, 0.0f, 0.0f);  // Joint 2 (1.0 + 0.5)
            vertices[3].pos = glm::vec3(1.75f, 0.0f, 0.0f); // Tip     (1.5 + 0.25)
            initialized = true;
        }
        // 2. 뼈의 길이 배열 설정 (localPos의 크기)
        float lengths[3] = {
            glm::length(joints[1].localPos), // Root to Joint1 (1.0)
            glm::length(joints[2].localPos), // Joint1 to Joint2 (0.5)
            glm::length(joints[3].localPos)  // Joint2 to Tip   (0.25)
        };

        // 3. 목표 지점(Target) 설정
        // 시각적 확인을 위해 시간에 따라 상하좌우(8자 모양)로 움직이게 만듦
        glm::vec3 targetPos = glm::vec3(
            1.0f + sin(time * 1.5f) * 0.75f, // X축: 0.25 ~ 1.75 사이를 왕복 (거의 쫙 펴지는 구간 포함)
            cos(time * 2.0f) * 0.75f,        // Y축: -0.75 ~ 0.75 사이를 왕복
            0.0f
        );

        // 연산용 위치 배열 (이전 프레임의 위치에서 출발)
        glm::vec3 p[4];
        for (int i = 0; i < 4; i++) p[i] = vertices[i].pos;

        glm::vec3 rootPos = glm::vec3(0.0f, 0.0f, 0.0f); // 손바닥 기점은 고정

        // 4. FABRIK 알고리즘 수행
        int iterationLimit = 10;  // 반복 횟수 (보통 5~10회면 충분히 수렴함)
        float tolerance = 0.01f;  // 허용 오차

        for (int iter = 0; iter < iterationLimit; iter++) {
            // [탈출 조건] 끝점이 타겟에 충분히 가까워지면 연산 종료
            if (glm::distance(p[3], targetPos) < tolerance) break;

            // --- Backward Pass (끝점 -> Root 방향으로 당기기) ---
            p[3] = targetPos; // 끝점을 타겟에 억지로 맞춤
            for (int i = 2; i >= 0; i--) {
                // 현재 관절에서 다음 관절을 바라보는 방향 벡터 계산
                glm::vec3 dir = glm::normalize(p[i] - p[i + 1]);
                // 길이를 유지하며 현재 관절 위치 조정
                p[i] = p[i + 1] + dir * lengths[i];
            }

            // --- Forward Pass (Root -> 끝점 방향으로 밀어내기) ---
            p[0] = rootPos; // Root를 원래 위치에 억지로 맞춤
            for (int i = 1; i < 4; i++) {
                // 이전 관절에서 현재 관절을 바라보는 방향 벡터 계산
                glm::vec3 dir = glm::normalize(p[i] - p[i - 1]);
                // 길이를 유지하며 현재 관절 위치 조정
                p[i] = p[i - 1] + dir * lengths[i - 1];
            }
        }

        // 5. 계산된 위치를 렌더링용 정점 데이터에 적용
        for (size_t i = 0; i < vertices.size(); i++) {
            vertices[i].pos = p[i];
            vertices[i].color = glm::vec3(1.0f, 0.5f, 0.0f); // 주황색 뼈대
        }

        // 6. 타겟 위치에 십자선(+) 정점 추가
        float crossSize = 0.05f; // 십자선의 크기
        glm::vec3 targetColor = glm::vec3(0.0f, 1.0f, 0.0f); // 녹색

        // 가로선 (좌 -> 우)
        vertices[4].pos = targetPos + glm::vec3(-crossSize, 0.0f, 0.0f);
        vertices[4].color = targetColor;
        vertices[5].pos = targetPos + glm::vec3(crossSize, 0.0f, 0.0f);
        vertices[5].color = targetColor;

        // 세로선 (하 -> 상)
        vertices[6].pos = targetPos + glm::vec3(0.0f, -crossSize, 0.0f);
        vertices[6].color = targetColor;
        vertices[7].pos = targetPos + glm::vec3(0.0f, crossSize, 0.0f);
        vertices[7].color = targetColor;

        // Vertex Buffer 갱신 (GPU로 데이터 전송)
        memcpy(vertexBufferMapped, vertices.data(), sizeof(Vertex) * vertices.size());
    }

    void updateJacobianKinematics(float time, const std::vector<NoteEvent>& activeNotes,
                                  const std::vector<NoteEvent>& upcomingNotes = std::vector<NoteEvent>()) {
        const float nowMs = std::fmod(time * 1000.0f, songLengthMs);
        // 프레임레이트와 무관한 보간을 위한 dt 계산 (긴 멈춤 후 손목이 순간이동하지 않도록 상한을 둠)
        static float lastTime = time;
        float dt = glm::clamp(time - lastTime, 0.0f, 0.1f);
        lastTime = time;

        // --- [손목 자세: 회전(yaw/roll) + 위치(x 앞뒤, y 높이, z 좌우)] ---
        // 손목(wristPos)은 진짜 손목(hand_r)이고, 손가락 뿌리는 손 좌표계에서 손바닥 길이만큼 앞(rootOffset)에 있다.
        // 손목이 돌면 손바닥이 지렛대가 되어 뿌리가 함께 옮겨가므로, 손목 위치는 "현재 회전에서 맡은 손가락의
        // 뿌리가 건반 위에 오는 위치"를 회전을 거꾸로 풀어서 구한다.
        float latestOnsetMs[2] = { -1.0f, -1.0f };
        float latestWristXmm[2] = { std::numeric_limits<float>::quiet_NaN(), std::numeric_limits<float>::quiet_NaN() };
        float latestXOnsetMs[2] = { -1.0f, -1.0f };
        float keyYSum[2] = { 0.0f, 0.0f };
        int noteCount[2] = { 0, 0 };
        for (const auto& note : activeNotes) {
            if (note.finger < 1 || note.finger > 5) continue;
            const int h = note.hand;
            keyYSum[h] += getKeyPosition(note.pitch).y;
            noteCount[h]++;
            if (note.time_ms > latestXOnsetMs[h]) { latestXOnsetMs[h] = note.time_ms; latestWristXmm[h] = note.wrist_x_mm; }
            // 운지법 값은 화음(온셋) 단위다. 지속음이 겹치면 가장 최근에 시작한 화음의 목표를 따른다.
            if (gUseWristRotation && note.time_ms > latestOnsetMs[h]) {
                latestOnsetMs[h] = note.time_ms;
                wristYawTargetDeg[h] = std::clamp(note.wrist_yaw_deg + kWristYawBaseDeg, -kWristYawLimitDeg, kWristYawLimitDeg);
                wristRollTargetDeg[h] = std::clamp(kWristRollGain * note.wrist_roll_deg, -kWristRollLimitDeg, kWristRollLimitDeg);
            }
        }
        // 누르는 음이 없으면 회전 목표도 위치 목표처럼 마지막 값을 유지한다.

        // 1. 회전 보간: roll 이 0 / ±12 계단이라 그대로 쓰면 튄다(14번 문서 4절). 위치와 같은 지수 감쇠에
        //    최대 각속도 제한을 더해, 큰 계단(예: yaw 15 -> -15)에서도 손가락 각도가 한 프레임에 크게 뛰지 않게 한다.
        const float wristTurnRate = 7.7f;
        const float wristTurnMaxDegPerSec = 120.0f;
        const float turnAlpha = 1.0f - std::exp(-wristTurnRate * dt);
        auto approachDeg = [&](float current, float target) {
            const float limit = wristTurnMaxDegPerSec * dt;
            return current + std::clamp((target - current) * turnAlpha, -limit, limit);
        };
        for (int h = 0; h < 2; h++) {
            if (!wristInitialized) {
                wristYawDeg[h] = wristYawTargetDeg[h];
                fingerRollDeg[h] = wristRollTargetDeg[h];
            }
            wristYawDeg[h] = approachDeg(wristYawDeg[h], wristYawTargetDeg[h]);
            fingerRollDeg[h] = approachDeg(fingerRollDeg[h], wristRollTargetDeg[h]);
            reachRollDeg[h] = approachDeg(reachRollDeg[h], reachRollTargetDeg[h]);
            wristRollDeg[h] = std::clamp(fingerRollDeg[h] + reachRollDeg[h], -kWristRollLimitDeg, kWristRollLimitDeg);
            wristRot[h] = wristRotation(h, wristYawDeg[h], wristRollDeg[h]);
        }

        // 2. 위치 목표. 손목이 누르는 건반 쪽으로 미리 다가가야 손가락이 거의 다 펴지지 않고 자연스럽게 굽혀짐
        // (손가락 뿌리에서 wristReachMargin 만큼 앞에 건반이 오게 함). 검은 건반은 더 안쪽(X+)이라 그 깊이 차이의
        // kWristDepthGain 만큼 손목이 따라 들어가고, 나머지는 손가락이 뻗어서 처리한다.
        // 1.2 -> 0.7 (12/2): 손목을 높이면서(baseWristY) 손가락이 아래로 더 뻗어야 해 손끝 오차가 커졌다(0.51 -> 0.72 cm).
        // 손목을 앞으로(뿌리→타건 거리를 줄여) 옮겨 되찾는다. 1.2 / 1.0 / 0.9 / 0.8 / 0.7 / 0.6 / 0.5 비교에서 0.7 이 균형이 가장 좋았다.
        const float wristReachMargin = kWristReachMargin;   // 갈고리 손 완화 1.2 (기존 0.8f) -> 손목 높임과 함께 0.7 (PH_WRIST_REACH_MM)
        const float whiteKeyPressX = 0.8f;
        glm::vec2 wristXZSum[2] = { glm::vec2(0.0f), glm::vec2(0.0f) };
        // 이 음을 누르기 좋은 손목 위치(x, z)
        auto wristXZForNote = [&](const NoteEvent& note) {
            const int h = note.hand;
            const int fingerIdx = h * 5 + (note.finger - 1);
            glm::vec3 key = getKeyPosition(note.pitch);
            {
                const bool shortOnBlack = getKeyLayout(note.pitch).isBlack && (note.finger == 1 || note.finger == 5);
                key.x = whiteKeyPressX + (key.x - whiteKeyPressX) * (shortOnBlack ? kWristDepthGainShortOnBlack : kWristDepthGain);
            }
            // 손 좌표계에서 이 손가락의 "건반을 누를 자리": 손가락 뿌리 줄 앞 wristReachMargin, 좌우는 이 손가락 줄.
            // (엄지도 뿌리 줄 기준으로 잡는다. 엄지가 짧은 것은 getFingerPressPosition 의 타건 지점이 맡는다.)
            // 뿌리 줄은 손가락마다 실측 위치(새끼 쪽일수록 뒤). 엄지는 CMC 가 중지 뿌리보다 5.6 cm 뒤라 뿌리 줄 기준이 맞지 않는다.
            // 기준 자세의 엄지 끝(손 좌표계 앞 9.54, 옆 -4.01 cm)보다 kThumbLaneReachCm 앞을 엄지가 누를 자리로 둔다.
            const float pinkySideZ = (h == 0) ? -1.0f : 1.0f;
            const glm::vec3 lane = (note.finger == 1)
                ? glm::vec3((kThumbRefTipCm[0] + kThumbLaneReachCm) * kIkUnitPerCm, 0.0f, pinkySideZ * kThumbRefTipCm[1] * kIkUnitPerCm)
                : glm::vec3(hand[fingerIdx].rootOffset.x + wristReachMargin, 0.0f, hand[fingerIdx].rootOffset.z);
            const glm::vec3 w = key - wristRot[h] * lane;
            return glm::vec2(w.x, w.z);
        };
        for (const auto& note : activeNotes) {
            if (note.finger < 1 || note.finger > 5) continue;
            wristXZSum[note.hand] += wristXZForNote(note);
        }
        // [미리 보기] 손마다 다음 화음(가장 이른 시작 시각에서 30 ms 안의 음들)의 손목 자리와 남은 시간
        float nextOnsetMs[2] = { 1e9f, 1e9f };
        for (const auto& note : upcomingNotes)
            if (note.finger >= 1 && note.finger <= 5) nextOnsetMs[note.hand] = std::min(nextOnsetMs[note.hand], note.time_ms);
        glm::vec2 nextXZSum[2] = { glm::vec2(0.0f), glm::vec2(0.0f) };
        int nextCount[2] = { 0, 0 };
        for (const auto& note : upcomingNotes) {
            if (note.finger < 1 || note.finger > 5 || note.time_ms > nextOnsetMs[note.hand] + 30.0f) continue;
            nextXZSum[note.hand] += wristXZForNote(note);
            nextCount[note.hand]++;
        }
        bool pinkyPressingHand[2] = { false, false };   // 새끼가 누르는 중 (손목 옆 이동·낮추기)
        for (int h = 0; h < 2; h++) {
            if (nextCount[h] > 0) {
                const glm::vec2 next = nextXZSum[h] / float(nextCount[h]);
                // 누르는 음이 없으면 다음 화음 자리로 바로 출발, 있으면 남은 시간이 줄수록 최대 PH_LOOKAHEAD_WRIST_PCT 까지 옮겨 감
                const float closeness = std::clamp(1.0f - (nextOnsetMs[h] - nowMs) / kLookaheadMs, 0.0f, 1.0f);
                const float wNext = (noteCount[h] == 0) ? 1.0f : closeness * kLookaheadWristPct * 0.01f;
                const glm::vec2 cur = (noteCount[h] == 0) ? glm::vec2(wristTargetPos[h].x, wristTargetPos[h].z)
                                                          : wristXZSum[h] / float(noteCount[h]);
                const glm::vec2 t = glm::mix(cur, next, wNext);
                wristTargetPos[h].x = t.x;
                wristTargetPos[h].z = t.y;
            }
            if (noteCount[h] == 0) continue;
            if (nextCount[h] == 0) {
                wristTargetPos[h].x = wristXZSum[h].x / noteCount[h];
                wristTargetPos[h].z = wristXZSum[h].y / noteCount[h];
            }
            // 새끼가 누르는 동안 손목을 새끼 쪽으로 (PH_PINKY_SIDE_MM). 손 좌표계 옆 축이라 손목 yaw 를 따라 돈다.
            bool& pinkyPressing = pinkyPressingHand[h];
            for (const auto& note : activeNotes) if (note.hand == h && note.finger == 5) pinkyPressing = true;
            if (pinkyPressing && kPinkySideMm != 0.0f) {
                const float pinkySide = (h == 0) ? -1.0f : 1.0f;
                const glm::vec3 s = wristRot[h] * glm::vec3(0.0f, 0.0f, pinkySide * kPinkySideMm * 0.1f * kIkUnitPerCm);
                wristTargetPos[h].x += s.x;
                wristTargetPos[h].z += s.z;
            }
            if (gUseFingeringWristX && !std::isnan(latestWristXmm[h])) {
                // 운지법 가로 좌표(mm, A0 왼쪽 모서리 원점, 백건 중심 = index*W + W/2) -> IK z (C4 중심 = 0).
                // C4 는 A0 부터 23번째 흰 건반이라 C4 중심 = 23.5 W.
                const float wMm = kWhiteKeyWidthCm * 10.0f;
                wristTargetPos[h].z = (latestWristXmm[h] - 23.5f * wMm) * 0.1f * kIkUnitPerCm;
            }
            // 검은 건반 비중이 높을수록 손목을 아주 살짝 들어올리는 작은 보정치 (건반 높이차 0.15의 30%만 반영)
            const float whiteKeyPressY = -0.5f;
            const float blackKeyWristLift = 0.3f;
            wristBlackBias[h] = (keyYSum[h] / noteCount[h] - whiteKeyPressY) * blackKeyWristLift;
        }

        // 2-1. [도달 범위 보정] (PH_REACH_FIX) 위 목표는 누르는 음마다 구한 손목 자리의 평균이라, 짧은 약지·새끼도 엄지·검지와
        // 같은 비중이다. 화음 바깥 손가락이 닿지 않던 원인(오른손 약지 뿌리->목표 1.01 길이, 왼손 새끼 옆으로 1.06 cm 부족·
        // 벌림 한계 28%). 닿지 않는 손가락이 있을 때만, 그 손가락이 필요한 방향으로 손목 목표를 옮긴다.
        for (int h = 0; h < 2; h++) { reachDropY[h] = 0.0f; reachRollTargetDeg[h] = 0.0f; }
        if (gReachFix > 0) {
            const float zsOf[2] = { -1.0f, 1.0f };                         // 새끼 쪽 z 부호
            const float sideMax = kReachSideMaxMm * 0.1f * kIkUnitPerCm, dropMax = kReachDropMaxMm * 0.1f * kIkUnitPerCm;
            // 누를 지점 근사: 이미 시작한 음은 고정된 타건 깊이, 새 음은 기본 깊이 (아래 3번에서 정하는 pressTarget 과 같은 규칙)
            auto approxPress = [&](const NoteEvent& note) {
                const bool black = getKeyLayout(note.pitch).isBlack;
                glm::vec3 t = getFingerPressPosition(note.pitch, note.finger);
                if (gUseBestPressX && note.finger != 1) {
                    const glm::vec3 key = getKeyPosition(note.pitch);
                    const uint64_t id = (uint64_t(note.hand) << 56) | (uint64_t(note.pitch & 0xFF) << 48) |
                                        (uint64_t(note.finger & 0xFF) << 40) | uint64_t(uint32_t(std::lround(note.time_ms)));
                    auto it = lockedPressX.find(id);
                    t = glm::vec3(it != lockedPressX.end() ? it->second : t.x, key.y, key.z);
                    t.y = key.y - keyPressDrop(t.x, black);
                } else {
                    t.y -= keyPressDrop(t.x, black);
                }
                return t;
            };
            for (int h = 0; h < 2; h++) {
                if (noteCount[h] == 0) continue;
                const float zs = zsOf[h];
                const float pinkyDrop = pinkyPressingHand[h] ? kPinkyDropMm * 0.1f * kIkUnitPerCm : 0.0f;
                const glm::vec3 w0(wristTargetPos[h].x, kWristBaseY + wristBlackBias[h] - pinkyDrop, wristTargetPos[h].z);
                // 손목 위치 w, 회전 R 에서 손가락별 필요한 손목 이동 (닿으면 0). shortY 는 뿌리가 내려가야 할 높이(>= 0)
                auto need = [&](const glm::vec3& w, const glm::mat3& R, const NoteEvent& note, float* shortY) {
                    const int f = note.finger - 1, i = h * 5 + f;
                    const glm::vec3 T = approxPress(note);
                    const glm::vec3 root = w + R * hand[i].rootOffset;
                    const glm::vec3 v = T - root;
                    const float L = (kSegmentCm[f][0] + kSegmentCm[f][1] + kSegmentCm[f][2]) * kIkUnitPerCm;
                    const float d = glm::length(v), dMax = kReachPct * 0.01f * L;
                    glm::vec3 c(0.0f);
                    if (d > dMax) c = v * ((d - dMax) / d);
                    // 벌림: 손 좌표계에서 손가락이 목표로 향하는 옆 각도 (abd + 는 -z 쪽)
                    const glm::vec3 lv = glm::transpose(R) * (v - c);
                    if (f != 0 && lv.x > 1e-4f) {   // 엄지는 손허리뼈가 기울어 있어 이 벌림 기준이 맞지 않는다: 거리 조건만
                        const float lim = std::tan(glm::radians(kReachAbdDeg)) * lv.x;
                        const float over = (lv.z > lim) ? lv.z - lim : (lv.z < -lim ? lv.z + lim : 0.0f);
                        c += R * glm::vec3(0.0f, 0.0f, over);
                    }
                    if (shortY) *shortY = std::max(0.0f, -c.y);
                    return c;
                };
                std::vector<NoteEvent> pressed;
                for (const auto& note : activeNotes) if (note.hand == h && note.finger >= 1 && note.finger <= 5) pressed.push_back(note);
                if (pressed.empty()) continue;
                // (a) roll: 운지법 roll 만 적용한 회전에서, 새끼 쪽 손가락의 높이 부족을 메우는 각도. roll + = 엄지 쪽 들림 = 새끼 쪽 내림
                float roll = 0.0f;
                if (kReachRollMaxDeg > 0.0f) {
                    const glm::mat3 R0 = wristRotation(h, wristYawDeg[h], fingerRollDeg[h]);
                    for (const auto& note : pressed) {
                        float sy = 0.0f;
                        need(w0, R0, note, &sy);
                        const float side = zs * hand[h * 5 + note.finger - 1].rootOffset.z;   // 새끼 쪽 거리 (+)
                        if (sy > 0.0f && side > 0.1f * kIkUnitPerCm)
                            roll = std::max(roll, glm::degrees(std::asin(std::min(1.0f, sy / side))));
                    }
                    roll = std::min(roll, kReachRollMaxDeg);
                }
                reachRollTargetDeg[h] = roll;
                // (b) 위치: 그 roll 을 넣은 회전에서 남은 부족을 손가락별 보정의 평균으로 4번 나눠 메운다
                const glm::mat3 R1 = wristRotation(h, wristYawDeg[h], std::clamp(fingerRollDeg[h] + roll, -kWristRollLimitDeg, kWristRollLimitDeg));
                glm::vec3 corr(0.0f);
                for (int it = 0; it < 4; it++) {
                    glm::vec3 sum(0.0f); int n = 0;
                    for (const auto& note : pressed) {
                        const glm::vec3 c = need(w0 + corr, R1, note, nullptr);
                        if (glm::length(c) > 1e-5f) { sum += c; n++; }
                    }
                    if (n == 0) break;
                    corr += sum / float(n);
                    const glm::vec2 xz(corr.x, corr.z);
                    if (glm::length(xz) > sideMax) { const glm::vec2 k = xz * (sideMax / glm::length(xz)); corr.x = k.x; corr.z = k.y; }
                    corr.y = std::clamp(corr.y, -dropMax, 0.0f);       // 올리지는 않는다 (손가락 관절이 손목 위로 올라오는 쪽)
                }
                wristTargetPos[h].x += corr.x;
                wristTargetPos[h].z += corr.z;
                reachDropY[h] = corr.y;
            }
        }

        if (!wristInitialized) {
            for (int h = 0; h < 2; h++) wristPos[h] = wristTargetPos[h];
            wristInitialized = true;
        }

        // 3. 위치 보간: 지수 감쇠 alpha = 1 - exp(-rate * dt)
        // (rate 값은 기존 60FPS 기준 프레임당 0.12 / 0.15 와 같은 체감 속도가 되도록 맞춤)
        const float wristMoveRate = 7.7f;
        const float wristLiftRate = 9.75f;
        const float wristMoveAlpha = 1.0f - std::exp(-wristMoveRate * dt);
        const float wristLiftAlpha = 1.0f - std::exp(-wristLiftRate * dt);
        // 0.35 -> 0.65 (12/2, 흰 건반 윗면 위 약 4.7 -> 6.2 cm): 손목이 낮아 손가락 관절(주로 중지 PIP)이 손목보다 위로
        // 올라왔다(프레임 72.8%, 최대 1.4 cm). 0.35 / 0.45 / 0.55 / 0.60 / 0.65 비교에서 0.65 부터 0.3% 이하.
        const float baseWristY = kWristBaseY;    // 갈고리 손 완화 (기존 0.1f, 그 전 0.3f, 0.35f) -> 0.65 (PH_WRIST_HEIGHT_MM)
        const float arcMultiplier = 0.2f;  // 이동 중 손목이 들리는 높이 가중치
        for (int h = 0; h < 2; h++) {
            glm::vec3& cur = wristPos[h];
            const glm::vec3& target = wristTargetPos[h];
            cur.x = glm::mix(cur.x, target.x, wristMoveAlpha);
            cur.z = glm::mix(cur.z, target.z, wristMoveAlpha);
            // Y축(상하) 아치형 곡선 + 검은 건반 보정: 남은 이동 거리(XZ)가 멀수록, 검은 건반을 누를수록 손목을 들어올림
            const float remainingTravel = glm::length(glm::vec2(target.x - cur.x, target.z - cur.z));
            // 새끼가 누르는 동안 손목을 낮춘다 (PH_PINKY_DROP_MM): 새끼는 손목 높이에서 아래로 닿지 않아 막대처럼 뻗었다
            const float pinkyDrop = pinkyPressingHand[h] ? kPinkyDropMm * 0.1f * kIkUnitPerCm : 0.0f;
            const float targetY = baseWristY + remainingTravel * arcMultiplier + wristBlackBias[h] - pinkyDrop + reachDropY[h];
            cur.y = glm::mix(cur.y, targetY, wristLiftAlpha);
        }

        wristCenterZ = (wristPos[0].z + wristPos[1].z) * 0.5f;

        // --- [FK 계산 람다] --- 손목 위치 -> 손목 회전 -> 손바닥(rootOffset) -> 손가락 관절
        // 관절 각도는 손 좌표계 기준이라 손목 회전과 분리되어 그대로 UE 손가락 뼈에 들어간다.
        auto computeFK = [&](int fingerIdx) {
            const int h = (fingerIdx < 5) ? 0 : 1;
            glm::mat4 globalTransform = glm::translate(glm::mat4(1.0f), wristPos[h]) * glm::mat4(wristRot[h]) *
                                        glm::translate(glm::mat4(1.0f), hand[fingerIdx].rootOffset);

            hand[fingerIdx].joints[0].pos = glm::vec3(globalTransform[3]);
            hand[fingerIdx].joints[0].globalTransform = globalTransform;

            for (int i = 0; i < 3; i++) {
                glm::mat4 R = glm::mat4(1.0f);
                R = glm::rotate(R, hand[fingerIdx].joints[i].angle.y, glm::vec3(0.0f, 1.0f, 0.0f));
                R = glm::rotate(R, hand[fingerIdx].joints[i].angle.x, glm::vec3(0.0f, 0.0f, 1.0f));
                R = glm::rotate(R, hand[fingerIdx].joints[i].angle.z, glm::vec3(1.0f, 0.0f, 0.0f));

                glm::mat4 T = glm::translate(glm::mat4(1.0f), hand[fingerIdx].joints[i + 1].localPos);
                // 엄지는 CMC 회전(손 기준 축 변화량) 뒤에 손허리뼈 기준 방향·맞섬 roll 이 들어간다 (검지~소지는 단위 행렬)
                globalTransform = globalTransform * R * (i == 0 ? hand[fingerIdx].baseRot : glm::mat4(1.0f)) * T;

                hand[fingerIdx].joints[i + 1].pos = glm::vec3(globalTransform[3]);
                hand[fingerIdx].joints[i + 1].globalTransform = globalTransform;
            }
            };
        // 관절 상태를 건드리지 않고 주어진 각도(라디안, joints[j].angle 과 같은 성분)로 손끝 위치만 계산
        auto fkTip = [&](int fingerIdx, const glm::vec3 ang[3]) {
            const int h = (fingerIdx < 5) ? 0 : 1;
            glm::mat4 M = glm::translate(glm::mat4(1.0f), wristPos[h]) * glm::mat4(wristRot[h]) *
                          glm::translate(glm::mat4(1.0f), hand[fingerIdx].rootOffset);
            for (int j = 0; j < 3; j++) {
                glm::mat4 R = glm::rotate(glm::mat4(1.0f), ang[j].y, glm::vec3(0.0f, 1.0f, 0.0f));
                R = glm::rotate(R, ang[j].x, glm::vec3(0.0f, 0.0f, 1.0f));
                R = glm::rotate(R, ang[j].z, glm::vec3(1.0f, 0.0f, 0.0f));
                M = M * R * (j == 0 ? hand[fingerIdx].baseRot : glm::mat4(1.0f)) *
                    glm::translate(glm::mat4(1.0f), hand[fingerIdx].joints[j + 1].localPos);
            }
            return glm::vec3(M[3]);
        };
        // 2. 각 손가락별 C코드와 F코드 타겟 위치 정의
        // glm::vec3 targetsC[5];
        // glm::vec3 targetsF[5];
        // 
        // float shiftZ = -2.0f;
        // float pressX = 1.3f;
        // float liftX = 1.25f;
        // float pressY = -0.5f; // 건반을 누른 상태의 높이
        // float liftY = -0.1f;  // 건반에서 뗀 상태의 높이
        // //float baseZ[5] = { 0.6f, 0.6f, 0.2f, -0.2f, -0.6f }; // 손가락별 기본 Z 위치
        // 
        // float keyC = -0.6f + shiftZ;
        // float keyD = -0.4f + shiftZ;
        // float keyE = -0.2f + shiftZ;
        // float keyF = 0.0f + shiftZ;
        // float keyG = 0.2f + shiftZ;
        // float keyA = 0.4f + shiftZ;
        // 
        // // [C 코드] 5-3-1 운지법 (새끼:C, 중지:E, 엄지:G)
        // targetsC[0] = glm::vec3(pressX, pressY, keyG); // [0] 엄지: G (누름)
        // targetsC[1] = glm::vec3(liftX, liftY, keyF); // [1] 검지: F (뗌)
        // targetsC[2] = glm::vec3(pressX, pressY, keyE); // [2] 중지: E (누름)
        // targetsC[3] = glm::vec3(liftX, liftY, keyD); // [3] 약지: D (뗌)
        // targetsC[4] = glm::vec3(pressX, pressY, keyC); // [4] 새끼: C (누름)
        // 
        // // [F 코드] 5-2-1 운지법 (새끼:C, 검지:F, 엄지:A)
        // targetsF[0] = glm::vec3(pressX, pressY, keyA); // [0] 엄지: A (누름)
        // targetsF[1] = glm::vec3(pressX, pressY, keyF); // [1] 검지: F (누름)
        // targetsF[2] = glm::vec3(liftX, liftY, keyE); // [2] 중지: E (뗌)
        // targetsF[3] = glm::vec3(liftX, liftY, keyD); // [3] 약지: D (뗌)
        // targetsF[4] = glm::vec3(pressX, pressY, keyC); // [4] 새끼: C (누름)
        // 
        // // 현재 시간에 맞는 목표 위치 보간(Interpolation)
        // glm::vec3 currentTargets[5];
        // float fingerLiftArc = std::sin(t * 3.141592f) * 0.35f;
        // 
        // for (int i = 0; i < 5; i++) {
        //     currentTargets[i] = glm::mix(targetsC[i], targetsF[i], blend);
        //     currentTargets[i].y += fingerLiftArc;
        // }

        // --- [손가락 타겟 로직 (프레임 간 보간 및 낙하 궤적 추가)] ---
        glm::vec3 desiredTargets[10]; // 손가락이 최종적으로 가야 할 목표 지점

        // 1. 대기 상태 위치 설정. 거의 일자로 편 상태(-0.1)는 관절이 굽힘 쪽으로만 넉넉하고
        // 펴는 쪽 여유가 거의 없는 이 손가락 구조에서 오히려 수렴이 안 되는 어려운 자세였음
        // (디버그로 확인: err~0.3 고착). 실제 이완된 손가락처럼 자연스럽게 아래로 굽은
        // 자세를 목표로 삼아 관절 한계와 맞는 자세로 바꿈.
        const glm::vec3 restOffset(0.9f, -0.35f, 0.0f);
        // 엄지는 뿌리(CMC)가 4.5 cm 뒤에 있고 사슬이 1.72 단위(8.8 cm)로 길어서, 위 대기 지점(뿌리에서 0.97 단위)으로
        // 보내면 사슬을 접어야만 닿는다. 그러면 솔버가 CMC를 위로 젖히고(-38도) MCP를 94도 꺾는 갈고리 자세로 수렴했다
        // (deb_clai 대기 프레임 56% 전부, UE 에서 엄지 끝이 잘록해 보인 원인). 흰 건반 타건 지점(뿌리 기준 약 1.48, -0.4)
        // 바로 위에 대기시켜 누를 때와 비슷한 자세(-12/34/28도)로 쉬게 한다.
        const glm::vec3 thumbRestOffset(1.5f, -0.35f, 0.0f);
        (void)restOffset; (void)thumbRestOffset; // 아래 계산으로 대체 (이전 고정 오프셋, 기록용)
        // [대기 목표 재설계] 위 고정 오프셋은 손가락 길이와 무관해서 중지·약지는 관절 한계 안에서 닿을 수 없는
        // 자리였음(뿌리에서 4.9 cm = 길이의 54~57%, 쉬는 프레임 95% 이상이 1 cm 넘게 빗나감).
        // - 높이: 손끝 아래 건반 윗면에서 kRestLift 만큼만 띄움 (타건 높이 바로 위)
        // - 앞뒤: 그 높이에서 "편한 곡선 자세"(PIP/DIP 는 이완 각도로 고정, MCP 만 돌림)로 닿는 거리
        // - 좌우: 자기 손가락 줄 (손 좌표계, 손목 회전을 따라 돎)
        const float kRestLift = (5.0f - kRestDropMm) * 0.1f * kIkUnitPerCm;          // 건반 위 0.5 cm - PH_REST_DROP_MM (기본 0.2 cm)
        const float kThumbRestLift = (kThumbRestLiftMm - kRestDropMm) * 0.1f * kIkUnitPerCm;   // 엄지: 뼈대 최저점 높이 (아래 thumbRestTip)
        const float kWhiteTopY = -0.5f, kBlackTopY = -0.35f;  // initPianoKeyboard 와 동일
        const float kBlackKeyStartX = kBlackKeyFrontX;        // 검은 건반이 시작되는 깊이(손목 쪽 끝)
        // [이웃 깊이 따라가기] 쉬는 손가락이 혼자 앞쪽(편한 깊이)에 있고 이웃이 검은 건반처럼 깊이 누르면,
        // 누르는 손가락이 쉬는 손가락 위/아래를 가로질러 겹치고 꼬여 보였다. 쉬는 손가락(검지~소지)의 앞뒤 거리를
        // 누르는 이웃 손끝의 앞뒤 거리 쪽으로 끌어당겨 손가락들이 나란히 놓이게 한다. 가까운 이웃일수록 강하게 따른다.
        const float kRestFollowNeighbor[4] = { 0.0f, 1.0f, 0.4f, 0.15f }; // 손가락 간격 0/1/2/3 의 가중치
        const float kRestFollowMax = 0.8f;                               // 최대 따라가는 비율
        // 쉬는 손가락의 좌우 줄: 뿌리에서 기준 자세 벌림 각도 방향으로 fwd 만큼 뻗었을 때의 손 좌표계 z
        auto restSplay = [&](int i, float fwd) {
            const float midAbd = hand[(i / 5) * 5 + 2].refAbdDeg;
            const float abd = midAbd + kRestSplayPct * 0.01f * (hand[i].refAbdDeg - midAbd);   // 중지 방향 기준으로 벌림을 줄임
            return hand[i].rootOffset.z - fwd * std::tan(glm::radians(abd)); // abd + 는 +y 회전 = -z 쪽
        };
        // [타건 깊이 최적화] 예전에는 손가락마다 고정된 깊이(흰 0.8 / 검은 1.3)를 눌러서, 손목이 조금만 어긋나도
        // 손가락이 무리하게 뻗거나 접혔다. 좌우(z)는 건반 중앙, 높이(y)는 눌린 높이로 두고, 앞뒤(x)만 건반 길이 안에서
        // 그 손가락이 편한 곡선 자세(대기 자세와 같은 모양, MCP 만 돌림)로 닿는 깊이로 고른다. 손목은 도착할 자리
        // (wristTargetPos)를 기준으로 계산하고, 누르는 순간 고른 깊이는 뗄 때까지 고정한다(건반 위에서 미끄러지지 않게).
        const float kPressEdge = 0.5f * kIkUnitPerCm;                       // 건반 앞뒤 끝에서 남기는 여유 (0.5 cm)
        // 흰 건반은 검은 건반 사이로 들어간 깊은 부분(x > 0.9)을 누르지 않는다. 처음엔 건반 끝(1.5)까지 허용했더니
        // 검지·중지가 흰 건반을 검은 건반 깊이(앞 끝에서 3.3 cm)로 눌러 부자연스러웠다. 검은 건반 앞 끝 0.25 cm 앞까지만.
        const float kWhiteKeyMinX = kWhiteKeyFrontX + kPressEdge, kWhiteKeyMaxX = kBlackKeyFrontX - 0.5f * kPressEdge;
        const float kBlackKeyMinX = kBlackKeyFrontX + kPressEdge, kBlackKeyMaxX = kBlackKeyBackX - kPressEdge;
        auto comfortPressX = [&](int i, int h, float keyY) {
            const int f = i % 5;
            // 높이는 기본 높이 아래로 내려가지 않게 한다: 새끼가 누르느라 손목이 잠깐 낮아진(PH_PINKY_DROP_MM) 순간에 시작한 음은
            // 낮은 손목 기준 깊이로 고정되어, 손목이 다시 올라가면 닿지 않았다(약지 실패 38 -> 56%).
            const glm::vec3 wristAt(wristTargetPos[h].x, std::max(wristPos[h].y, kWristBaseY), wristTargetPos[h].z);
            if (f == 0) {   // 엄지: 거의 편 MCP/IP 5도, CMC 굽힘만 이분 탐색해 손끝이 keyY 에 오는 깊이
                const JointLimits& lim = hand[i].joints[0].limits;
                float lo = lim.flexionExtension.x, hi = lim.flexionExtension.y;
                glm::vec3 ang[3] = { glm::vec3(0.0f), glm::vec3(-glm::radians(5.0f), 0.0f, 0.0f), glm::vec3(-glm::radians(5.0f), 0.0f, 0.0f) };
                const glm::vec3 saved = wristPos[h];
                wristPos[h] = wristAt;                       // fkTip 은 wristPos 를 쓰므로 잠시 도착 위치로 바꿔 계산
                for (int it = 0; it < 24; it++) {
                    ang[0].x = 0.5f * (lo + hi);
                    if (fkTip(i, ang).y > keyY) hi = ang[0].x; else lo = ang[0].x;
                }
                ang[0].x = 0.5f * (lo + hi);
                const float x = fkTip(i, ang).x;
                wristPos[h] = saved;
                return x;
            }
            const float a1 = glm::radians(45.0f), a2 = glm::radians(20.0f);   // 대기 자세와 같은 PIP / DIP
            const float* L = kSegmentCm[f];
            const float sx = L[0] + L[1] * std::cos(a1) + L[2] * std::cos(a1 + a2);
            const float sy = L[1] * std::sin(a1) + L[2] * std::sin(a1 + a2);
            const float reach = std::sqrt(sx * sx + sy * sy) * kIkUnitPerCm;
            const glm::vec3 rootW = wristAt + wristRot[h] * hand[i].rootOffset;
            const float drop = std::clamp(rootW.y - keyY, 0.0f, 0.95f * reach);
            const float fwd = std::sqrt(reach * reach - drop * drop);
            return (wristAt + wristRot[h] * (hand[i].rootOffset + glm::vec3(fwd, 0.0f, 0.0f))).x;
        };
        {
            std::set<uint64_t> alive;
            for (const auto& note : activeNotes) {
                if (note.finger < 1 || note.finger > 5) continue;
                const int i = note.hand * 5 + (note.finger - 1);
                // 엄지는 예전 고정 지점(건반 앞 끝에서 0.5 cm)을 유지: 엄지도 편한 깊이로 고르면 흰 건반 도달률이
                // 66 -> 58% 로 떨어졌다(엄지는 뿌리가 멀어 건반 앞쪽을 누르는 것이 가장 덜 뻗는 자세).
                if (!gUseBestPressX || note.finger == 1) {
                    pressTarget[i] = getFingerPressPosition(note.pitch, note.finger);
                    pressTarget[i].y -= keyPressDrop(pressTarget[i].x, getKeyLayout(note.pitch).isBlack);
                    continue;
                }
                const glm::vec3 key = getKeyPosition(note.pitch);      // 좌우 중앙, 눌린 높이
                const bool black = getKeyLayout(note.pitch).isBlack;
                const uint64_t id = (uint64_t(note.hand) << 56) | (uint64_t(note.pitch & 0xFF) << 48) |
                                    (uint64_t(note.finger & 0xFF) << 40) | uint64_t(uint32_t(std::lround(note.time_ms)));
                alive.insert(id);
                auto it = lockedPressX.find(id);
                if (it == lockedPressX.end()) {
                    const float x = std::clamp(comfortPressX(i, note.hand, key.y),
                                               black ? kBlackKeyMinX : kWhiteKeyMinX, black ? kBlackKeyMaxX : kWhiteKeyMaxX);
                    it = lockedPressX.emplace(id, x).first;
                }
                pressTarget[i] = glm::vec3(it->second, key.y - keyPressDrop(it->second, black), key.z);   // 눌린 건반 높이
            }
            for (auto it = lockedPressX.begin(); it != lockedPressX.end();) it = alive.count(it->first) ? std::next(it) : lockedPressX.erase(it);
        }

        bool pressingNow[10] = {};
        float pressFwd[10] = {};      // 누르는 손가락: 손 좌표계에서 자기 뿌리 기준 앞쪽 거리
        for (const auto& note : activeNotes) {
            if (note.finger < 1 || note.finger > 5) continue;
            const int i = note.hand * 5 + (note.finger - 1);
            const glm::vec3 local = glm::transpose(glm::mat3(wristRot[note.hand])) * (pressTarget[i] - wristPos[note.hand]);
            pressingNow[i] = true;
            pressFwd[i] = local.x - hand[i].rootOffset.x;
        }
        for (int i = 0; i < 10; i++) {
            const int h = (i < 5) ? 0 : 1;
            const int f = i % 5;
            // 이완 자세 모양: 일반 손가락 PIP 45 / DIP 20도. 엄지는 거의 편 MCP 5 / IP 5도: IK의 엄지 굽힘축은 UE MetaHuman 에서
            // 손바닥 안쪽으로 말리는 방향이라, 예전 34 / 28도 대기 자세는 UE 에서 엄지가 손바닥 안으로 꺾여 보였다.
            const float a1 = glm::radians(f == 0 ? 5.0f : 45.0f);
            const float a2 = glm::radians(f == 0 ? 5.0f : 20.0f);
            const float* L = kSegmentCm[f];
            const float sx = L[0] + L[1] * std::cos(a1) + L[2] * std::cos(a1 + a2);
            const float sy = L[1] * std::sin(a1) + L[2] * std::sin(a1 + a2);
            const float reach = std::sqrt(sx * sx + sy * sy) * kIkUnitPerCm; // 뿌리 -> 손끝 거리 (이 모양일 때)

            const glm::vec3 rootW = wristPos[h] + wristRot[h] * hand[i].rootOffset;
            const float fingerLen = (L[0] + L[1] + L[2]) * kIkUnitPerCm;
            // 누르는 이웃(엄지 제외)의 앞뒤 거리 가중 평균
            float wSum = 0.0f, fwdSum = 0.0f;
            if (f != 0) {
                for (int g = 1; g < 5; g++) {
                    const int j = h * 5 + g;
                    if (g == f || !pressingNow[j]) continue;
                    const float w = kRestFollowNeighbor[std::abs(g - f)];
                    wSum += w; fwdSum += w * pressFwd[j];
                }
            }
            auto restTipAt = [&](float keyTopY) {
                const float drop = std::clamp(rootW.y - (keyTopY + kRestLift), 0.0f, 0.95f * reach);
                float fwd = std::sqrt(reach * reach - drop * drop);   // MCP 만 돌려 이 높이에 맞춘 앞쪽 거리
                if (wSum > 0.0f) {
                    const float alpha = kRestFollowMax * std::min(wSum, 1.0f);
                    fwd = glm::mix(fwd, fwdSum / wSum, alpha);
                    // 관절 한계 안에서 편하게 닿는 범위(뿌리 -> 손끝 거리가 손가락 길이의 65~95%)로 제한
                    const float dMin = 0.65f * fingerLen, dMax = 0.95f * fingerLen;
                    const float fMin = std::sqrt(std::max(0.0f, dMin * dMin - drop * drop));
                    const float fMax = std::sqrt(std::max(0.0f, dMax * dMax - drop * drop));
                    fwd = std::clamp(fwd, fMin, fMax);
                }
                // 좌우: 기준 자세의 벌림 방향(새끼 쪽일수록 더 벌어짐)으로 뻗은 줄
                // restSplay 는 뿌리 z 를 포함한 손 좌표계 z 다. 예전에는 rootOffset 에 더해 뿌리 z 가 두 번 들어가, 쉬는 검지·약지·소지가
                // 뿌리 간격만큼 더 벌어졌다(약지 손끝이 중지에서 4.0 cm, 뿌리 간격 1.87 cm). fea4c8a 부터 있던 버그 (12/2 수정).
                glm::vec3 tip = wristPos[h] + wristRot[h] * glm::vec3(hand[i].rootOffset.x + fwd, hand[i].rootOffset.y, restSplay(i, fwd));
                tip.y = keyTopY + kRestLift;
                return tip;
            };
            // 엄지: 손허리뼈가 기준 방향으로 기울고 맞섬 roll 이 있어 평면 계산이 맞지 않는다. MCP / IP 는 거의 편 5도로 두고
            // CMC 굽힘(손 기준 축 변화량)만 이분 탐색해 손끝이 건반 위 kRestLift 높이에 오게 한다.
            // [엄지 대기 높이] 다른 손가락처럼 손끝(뼈 끝)만 건반 위 0.5 cm 에 두면, 스키닝된 엄지는 뼈대 축 아래로
            // 살이 약 1 cm 있어 흰 건반 속으로 파묻혔다(쉬는 프레임 86% 가 뼈대 최저점 < 1 cm). 엄지는 손끝이 아니라
            // MCP / IP / 손끝 중 가장 낮은 점을 kThumbRestLift 높이에 둔다.
            auto thumbLowY = [&](const glm::vec3 ang[3]) {
                const int hh = (i < 5) ? 0 : 1;
                glm::mat4 M = glm::translate(glm::mat4(1.0f), wristPos[hh]) * glm::mat4(wristRot[hh]) *
                              glm::translate(glm::mat4(1.0f), hand[i].rootOffset);
                float lowY = 1e9f;
                for (int j = 0; j < 3; j++) {
                    glm::mat4 R = glm::rotate(glm::mat4(1.0f), ang[j].y, glm::vec3(0.0f, 1.0f, 0.0f));
                    R = glm::rotate(R, ang[j].x, glm::vec3(0.0f, 0.0f, 1.0f));
                    R = glm::rotate(R, ang[j].z, glm::vec3(1.0f, 0.0f, 0.0f));
                    M = M * R * (j == 0 ? hand[i].baseRot : glm::mat4(1.0f)) * glm::translate(glm::mat4(1.0f), hand[i].joints[j + 1].localPos);
                    lowY = std::min(lowY, M[3].y);
                }
                return lowY;
            };
            auto thumbRestTip = [&](float keyTopY) {
                const JointLimits& lim = hand[i].joints[0].limits;
                float lo = lim.flexionExtension.x, hi = lim.flexionExtension.y;  // angle.x: 작을수록 더 굽힘(아래)
                glm::vec3 ang[3] = { glm::vec3(0.0f), glm::vec3(-glm::radians(5.0f), 0.0f, 0.0f), glm::vec3(-glm::radians(5.0f), 0.0f, 0.0f) };
                const float wantY = keyTopY + kThumbRestLift;
                for (int it = 0; it < 24; it++) {
                    ang[0].x = 0.5f * (lo + hi);
                    if (thumbLowY(ang) > wantY) hi = ang[0].x; else lo = ang[0].x;
                }
                ang[0].x = 0.5f * (lo + hi);
                return fkTip(i, ang);
            };
            glm::vec3 tip = (f == 0) ? thumbRestTip(kWhiteTopY) : restTipAt(kWhiteTopY);
            // 손끝이 검은 건반 깊이까지 들어가면 검은 건반 윗면 기준으로 다시 잡아 건반 속으로 파고들지 않게 함
            if (tip.x > kBlackKeyStartX) tip = (f == 0) ? thumbRestTip(kBlackTopY) : restTipAt(kBlackTopY);
            desiredTargets[i] = tip;
        }

        // 2. 활성화된 Note 위치로 덮어쓰기
        for (const auto& note : activeNotes) {
            if (note.finger >= 1 && note.finger <= 5) {
                int fingerIdx = (note.hand * 5) + (note.finger - 1);
                desiredTargets[fingerIdx] = pressTarget[fingerIdx];
            }
        }

        // 2-0. [미리 다가가기] (PH_LOOKAHEAD_MS) 지금 쉬고 있고 곧 칠 음이 있는 손가락은 대기 자리에서 그 건반 위
        // (대기 높이)로 옮겨 간다. 남은 시간이 줄수록 강하게. 같은 손가락이 아직 앞 음을 누르고 있으면 떼고 나서 간다.
        if (kLookaheadMs > 0.0f) {
            float leadMs[10]; const NoteEvent* nextNote[10] = {};
            for (int i = 0; i < 10; i++) leadMs[i] = 1e9f;
            for (const auto& note : upcomingNotes) {
                if (note.finger < 1 || note.finger > 5) continue;
                const int i = note.hand * 5 + (note.finger - 1);
                if (pressingNow[i] || note.time_ms - nowMs >= leadMs[i]) continue;
                leadMs[i] = note.time_ms - nowMs; nextNote[i] = &note;
            }
            for (int i = 0; i < 10; i++) {
                if (!nextNote[i]) continue;
                const NoteEvent& note = *nextNote[i];
                const int h = note.hand;
                const bool black = getKeyLayout(note.pitch).isBlack;
                const glm::vec3 key = getKeyPosition(note.pitch);
                glm::vec3 hover = (note.finger == 1 || !gUseBestPressX)
                    ? getFingerPressPosition(note.pitch, note.finger)
                    : glm::vec3(std::clamp(comfortPressX(i, h, key.y), black ? kBlackKeyMinX : kWhiteKeyMinX, black ? kBlackKeyMaxX : kWhiteKeyMaxX),
                                0.0f, key.z);
                hover.y = (black ? kBlackTopY : kWhiteTopY) + kRestLift;
                const float early = std::min(kLookaheadEarlyMs, 0.9f * kLookaheadMs);
                const float closeness = std::clamp(1.0f - (leadMs[i] - early) / (kLookaheadMs - early), 0.0f, 1.0f);
                desiredTargets[i] = glm::mix(desiredTargets[i], hover, closeness);
            }
        }

        // 2-1. [좌우 비켜나기] 누르는 손가락이 옆 건반을 치려고 쉬는 이웃의 줄로 꺾여 들어오면 손끝이 서로 엇갈렸다
        // (한쪽만 누르는 이웃 쌍 프레임의 20~36%에서 손끝 좌우 순서 뒤집힘). 손 좌표계에서 검지~소지의 손끝 좌우 위치가
        // 원래 순서를 지키고 최소 kRestTipGap 만큼 떨어지도록 쉬는 손가락만 밀어낸다. 누르는 손가락 쪽에서 바깥으로 전파한다.
        const float kRestTipGap = 1.4f * kIkUnitPerCm;      // 손끝 최소 좌우 간격 (뿌리 간격 1.53 cm 보다 약간 좁게)
        const float kRestMaxSideDeg = 35.0f;                // 쉬는 손가락이 옆으로 비켜날 수 있는 최대 각도
        for (int h = 0; h < 2; h++) {
            const glm::mat3 R(wristRot[h]);
            const glm::mat3 Rt = glm::transpose(R);
            glm::vec3 local[5];
            for (int g = 1; g < 5; g++) local[g] = Rt * (desiredTargets[h * 5 + g] - wristPos[h]);
            const float s = (hand[h * 5 + 2].rootOffset.z > hand[h * 5 + 1].rootOffset.z) ? 1.0f : -1.0f; // 검지 -> 소지 방향
            auto pushed = [&](int g) { return !pressingNow[h * 5 + g]; };
            // 검지 -> 소지 방향: 앞 손가락보다 최소 간격만큼 바깥에
            for (int g = 2; g < 5; g++)
                if (pushed(g)) local[g].z = s * std::max(s * local[g].z, s * local[g - 1].z + kRestTipGap);
            // 소지 -> 검지 방향
            for (int g = 3; g >= 1; g--)
                if (pushed(g)) local[g].z = s * std::min(s * local[g].z, s * local[g + 1].z - kRestTipGap);
            for (int g = 1; g < 5; g++) {
                const int i = h * 5 + g;
                if (!pushed(g)) continue;
                // 비켜나는 양을 자기 줄 기준 최대 각도로 제한 (손가락이 과하게 벌어지지 않게)
                const float fwd = std::max(0.1f, local[g].x - hand[i].rootOffset.x);
                const float lane = restSplay(i, fwd);   // 기준 자세 벌림 방향의 자기 줄
                const float maxShift = fwd * std::tan(glm::radians(kRestMaxSideDeg));
                local[g].z = lane + std::clamp(local[g].z - lane, -maxShift, maxShift);
                // 기준 벌림 + 비켜나기 합이 벌림 관절 한계(±35도)를 넘지 않게, 일자 방향 기준 30도 안으로 제한
                const float maxTotal = fwd * std::tan(glm::radians(30.0f));
                local[g].z = hand[i].rootOffset.z + std::clamp(local[g].z - hand[i].rootOffset.z, -maxTotal, maxTotal);
                const float worldY = desiredTargets[i].y;      // 높이는 그대로 유지
                desiredTargets[i] = wristPos[h] + R * local[g];
                desiredTargets[i].y = worldY;
            }
        }

        // 3. 실제 IK가 추적할 부드러운 타겟 (Smoothed Targets)
        static glm::vec3 smoothedTargets[10];
        static bool firstTargetInit = true;
        if (firstTargetInit) {
            for (int i = 0; i < 10; i++) smoothedTargets[i] = desiredTargets[i];
            firstTargetInit = false;
        }

        for (int i = 0; i < 10; i++) {
            float fingerLerpSpeed = 0.25f; // 손가락 이동 속도 (값이 낮을수록 묵직함)

            // 기본 위치 보간
            glm::vec3 nextPos = glm::mix(smoothedTargets[i], desiredTargets[i], fingerLerpSpeed);

            // 이동 거리가 남아있을 때 위로 살짝 뜨도록 Y축 가중치 부여 (건반을 내리치는 모션)
            float dist = glm::distance(smoothedTargets[i], desiredTargets[i]);
            nextPos.y += dist * 0.08f;

            smoothedTargets[i] = nextPos;
        }
        for (int i = 0; i < 10; i++) { diagDesired[i] = desiredTargets[i]; diagSmoothed[i] = smoothedTargets[i]; diagPressing[i] = false; }
        for (const auto& note : activeNotes)
            if (note.finger >= 1 && note.finger <= 5) diagPressing[note.hand * 5 + note.finger - 1] = true;

        // 3. 자코비안 IK 알고리즘 적용
        // [진단 결과] 이전 프레임의 각도로 웜스타트하면 한 번 나쁜 국소 최적해(관절이
        // 한계각도에 고정됨)에 빠진 뒤 영원히 못 벗어남 (반복마다 살짝 당기는 방식도
        // 매 반복 주 목표와 경합하여 오히려 수렴을 방해함, 직접 확인함: 오차가 더 커짐).
        // 그래서 매 프레임 일자 자세(0도)에서 새로 푼다. PH_IK_DUAL 이면 직전 각도 출발 답도 후보로 둔다(위 상수 주석).
        // start 각도에서 반복 풀이하고, 손끝 오차(IK 단위)를 errOut 에 넣고 수렴 여부를 돌려준다.
        auto solveFrom = [&](int fingerIdx, const glm::vec3 start[3], float& errOut) {
            for (int i = 0; i < 3; i++) {
                hand[fingerIdx].joints[i].angle = start[i];
            }

            int iterationLimit = 40;
            float tolerance = 0.01f;
            glm::vec3 targetPos = smoothedTargets[fingerIdx]; // 개별 손가락 타겟 적용
            bool converged = false;
            for (int iter = 0; iter < iterationLimit; iter++) {
                computeFK(fingerIdx);

                glm::vec3 endEffector = hand[fingerIdx].joints[3].pos;
                glm::vec3 error = targetPos - endEffector;

                if (glm::length(error) < tolerance) { converged = true; break; }

                glm::vec3 J_cols[9];
                int dofIndex = 0;

                for (int i = 0; i < 3; i++) {
                    glm::vec3 p_i = hand[fingerIdx].joints[i].pos;
                    glm::mat4 globalRot = hand[fingerIdx].joints[i].globalTransform;

                    glm::mat4 ry = glm::rotate(glm::mat4(1.0f), hand[fingerIdx].joints[i].angle.y, glm::vec3(0.0f, 1.0f, 0.0f));
                    glm::mat4 rz = glm::rotate(glm::mat4(1.0f), hand[fingerIdx].joints[i].angle.x, glm::vec3(0.0f, 0.0f, 1.0f));

                    glm::vec3 axisY = glm::normalize(glm::vec3(globalRot * glm::vec4(0.0f, 1.0f, 0.0f, 0.0f)));
                    glm::vec3 axisX = glm::normalize(glm::vec3(globalRot * ry * glm::vec4(0.0f, 0.0f, 1.0f, 0.0f)));
                    glm::vec3 axisZ = glm::normalize(glm::vec3(globalRot * ry * rz * glm::vec4(1.0f, 0.0f, 0.0f, 0.0f)));

                    J_cols[dofIndex++] = glm::cross(axisX, endEffector - p_i);
                    J_cols[dofIndex++] = glm::cross(axisY, endEffector - p_i);
                    J_cols[dofIndex++] = glm::cross(axisZ, endEffector - p_i);
                }

                // glm::mat3 JJt = glm::mat3(0.0f);
                // for (int i = 0; i < 9; i++) {
                //     JJt += glm::outerProduct(J_cols[i], J_cols[i]);
                // }

                // float damping = 0.05f;
                // JJt += glm::mat3(1.0f) * (damping * damping);
                // 
                // glm::mat3 invJJt = glm::inverse(JJt);
                // glm::vec3 e_star = invJJt * error;
                // 
                // dofIndex = 0;
                // for (int i = 0; i < 3; i++) {
                //     glm::vec3 dTheta(
                //         glm::dot(J_cols[dofIndex], e_star),
                //         glm::dot(J_cols[dofIndex + 1], e_star),
                //         glm::dot(J_cols[dofIndex + 2], e_star)
                //     );
                // 
                //     float maxStep = 0.1f;
                //     float stepLen = glm::length(dTheta);
                //     if (stepLen > maxStep) {
                //         dTheta *= (maxStep / stepLen); // 방향은 유지하고 최대 길이만 제한
                //     }
                // 
                //     hand[fingerIdx].joints[i].angle.x += dTheta.x;
                //     hand[fingerIdx].joints[i].angle.y += dTheta.y;
                //     hand[fingerIdx].joints[i].angle.z += dTheta.z;
                //     dofIndex += 3;
                // 
                //     JointLimits& limits = hand[fingerIdx].joints[i].limits;
                //     hand[fingerIdx].joints[i].angle.x = std::clamp(hand[fingerIdx].joints[i].angle.x, limits.flexionExtension.x, limits.flexionExtension.y);
                //     hand[fingerIdx].joints[i].angle.y = std::clamp(hand[fingerIdx].joints[i].angle.y, limits.abductionAdduction.x, limits.abductionAdduction.y);
                //     hand[fingerIdx].joints[i].angle.z = std::clamp(hand[fingerIdx].joints[i].angle.z, limits.axialTwist.x, limits.axialTwist.y);
                // 
                //     //if (fingerIdx != 0 && (i == 1 || i == 2)) {
                //     //    hand[fingerIdx].joints[i].angle.x = std::max(-0.02f, hand[fingerIdx].joints[i].angle.x);
                //     //}
                // }
                float W_inv[9];
                int dofIndex_w = 0;
                for (int i = 0; i < 3; i++) {
                    JointLimits& limits = hand[fingerIdx].joints[i].limits;
                    glm::vec3 angle = hand[fingerIdx].joints[i].angle;

                    // 현재 각도가 한계치에 근접할수록 비용(W)을 급격히 늘려, W^-1 값을 0에 가깝게 만듦
                    auto calcWInv = [](float q, float min_q, float max_q) {
                        if (std::abs(max_q - min_q) < 1e-4f) return 0.0f; // 가동 불가 관절 (예: 엄지 외의 손가락 Z축)

                        float mid = (max_q + min_q) * 0.5f;
                        float range = (max_q - min_q) * 0.5f;
                        float normalized_q = (q - mid) / range; // -1.0 ~ 1.0 범위로 정규화

                        // 경계에 다가갈수록 급격히 증가하는 페널티 항 (요구사항 반영)
                        float penalty = std::pow(std::abs(normalized_q), 6.0f);
                        float w = 1.0f + 100.0f * penalty;
                        return 1.0f / w;
                        };

                    W_inv[dofIndex_w++] = calcWInv(angle.x, limits.flexionExtension.x, limits.flexionExtension.y);
                    W_inv[dofIndex_w++] = calcWInv(angle.y, limits.abductionAdduction.x, limits.abductionAdduction.y);
                    W_inv[dofIndex_w++] = calcWInv(angle.z, limits.axialTwist.x, limits.axialTwist.y);
                }

                // 2. Weighted DLS 매트릭스 계산 (J * W^-1 * J^T)
                glm::mat3 JWJt = glm::mat3(0.0f);
                for (int i = 0; i < 9; i++) {
                    JWJt += glm::outerProduct(J_cols[i], J_cols[i]) * W_inv[i];
                }

                // Damping 요소 추가 (특이점 회피)
                float damping = 0.05f;
                JWJt += glm::mat3(1.0f) * (damping * damping);

                glm::mat3 invJWJt = glm::inverse(JWJt);
                glm::vec3 e_star = invJWJt * error;

                // 3. dTheta 계산 (W^-1 * J^T * e_star). [버그 수정] 예전에는 관절마다 따로
                // maxStep으로 잘랐는데, 이러면 지렛대가 큰 joint0(길이 1.0)와 작은
                // joint2(길이 0.25)가 매 반복 "같은" 각도만큼만 움직이도록 강제되어, 원래
                // 가중 역행렬이 의도한 관절별 분배 비율이 깨짐. 그 결과 지렛대가 작은
                // joint1/2가 실제 필요한 것보다 훨씬 빨리 한계각도까지 밀려버리고, joint0는
                // 못 따라잡아 전체가 나쁜 국소해에 고정됨 (반복별 디버그로 직접 확인).
                // 9개 DOF 전체를 하나의 벡터로 보고 총 스텝 길이만 제한해 비율을 보존함.
                glm::vec3 dThetaPerJoint[3];
                dofIndex = 0;
                for (int i = 0; i < 3; i++) {
                    dThetaPerJoint[i] = glm::vec3(
                        W_inv[dofIndex] * glm::dot(J_cols[dofIndex], e_star),
                        W_inv[dofIndex + 1] * glm::dot(J_cols[dofIndex + 1], e_star),
                        W_inv[dofIndex + 2] * glm::dot(J_cols[dofIndex + 2], e_star)
                    );
                    dofIndex += 3;
                }

                float maxStep = 0.1f;
                float totalStepLenSq = glm::dot(dThetaPerJoint[0], dThetaPerJoint[0]) + glm::dot(dThetaPerJoint[1], dThetaPerJoint[1]) + glm::dot(dThetaPerJoint[2], dThetaPerJoint[2]);
                float totalStepLen = std::sqrt(totalStepLenSq);
                float scale = (totalStepLen > maxStep) ? (maxStep / totalStepLen) : 1.0f;

                for (int i = 0; i < 3; i++) {
                    hand[fingerIdx].joints[i].angle += dThetaPerJoint[i] * scale;

                    // 4. 안전장치: 연산 오차로 인한 범위 이탈을 막기 위한 최종 하드 클램프
                    JointLimits& limits = hand[fingerIdx].joints[i].limits;
                    hand[fingerIdx].joints[i].angle.x = std::clamp(hand[fingerIdx].joints[i].angle.x, limits.flexionExtension.x, limits.flexionExtension.y);
                    hand[fingerIdx].joints[i].angle.y = std::clamp(hand[fingerIdx].joints[i].angle.y, limits.abductionAdduction.x, limits.abductionAdduction.y);
                    hand[fingerIdx].joints[i].angle.z = std::clamp(hand[fingerIdx].joints[i].angle.z, limits.axialTwist.x, limits.axialTwist.y);
                }
            }
            computeFK(fingerIdx);
            errOut = glm::length(targetPos - hand[fingerIdx].joints[3].pos);
            return converged;
        };
        for (int fingerIdx = 0; fingerIdx < 10; fingerIdx++) {
            glm::vec3 prevAng[3];                            // 직전 프레임 최종 각도 (이웃 벌림 제한까지 반영된 값)
            for (int i = 0; i < 3; i++) prevAng[i] = hand[fingerIdx].joints[i].angle;
            const glm::vec3 zero[3] = { glm::vec3(0.0f), glm::vec3(0.0f), glm::vec3(0.0f) };
            float err0 = 0.0f;
            bool converged = solveFrom(fingerIdx, zero, err0);
            if (gIkDual == 1 || (gIkDual == 2 && fingerIdx % 5 == 0)) {
                glm::vec3 ang0[3];
                for (int i = 0; i < 3; i++) ang0[i] = hand[fingerIdx].joints[i].angle;
                float err1 = 0.0f;
                const bool conv1 = solveFrom(fingerIdx, prevAng, err1);
                if (err1 <= err0 + kIkDualTolMm * 0.1f * kIkUnitPerCm) {
                    converged = conv1;                       // 직전 각도 답 유지 (이미 hand 에 들어 있음)
                } else {
                    for (int i = 0; i < 3; i++) hand[fingerIdx].joints[i].angle = ang0[i];
                    computeFK(fingerIdx);
                }
            }
            ikSolveCount[fingerIdx]++;
            if (!converged) ikFailCount[fingerIdx]++;
        }

        // 3-1. [이웃 벌림 차이 제한] 손가락을 따로 풀어서, 한 손가락만 옆 건반으로 크게 꺾이면 쉬는 이웃과 엇갈렸다.
        // 이웃(검지-중지, 중지-약지, 약지-소지)의 뿌리 벌림 각 차이 d(+ = 벌어짐, - = 모임)를 [min, max] 안으로 넣는다.
        // 각도는 손 앞 축 기준 IK 각 그대로(기준 자세 벌림 포함)라 실제로 손가락이 향하는 방향의 차이다.
        if (gAbdDiffMode > 0) {
            const float lo = glm::radians(kAbdDiffMinDeg), hi = glm::radians(kAbdDiffMaxDeg);
            for (int h = 0; h < 2; h++) {
                const float thumbSign = (h == 1) ? 1.0f : -1.0f;   // IK abd + = 오른손 엄지 쪽, 왼손 새끼 쪽
                bool changed[5] = {};
                for (int pass = 0; pass < 3; pass++) {             // 한 쌍을 고치면 옆 쌍이 바뀌므로 몇 번 훑는다
                    for (int g = 1; g < 4; g++) {
                        Finger& A = hand[h * 5 + g];          // 엄지 쪽
                        Finger& C = hand[h * 5 + g + 1];      // 새끼 쪽
                        const float d = thumbSign * (A.joints[0].angle.y - C.joints[0].angle.y);
                        const float delta = std::clamp(d, lo, hi) - d;   // d 에 더해야 할 양
                        if (std::abs(delta) < 1e-5f) continue;
                        const bool pa = diagPressing[h * 5 + g], pc = diagPressing[h * 5 + g + 1];
                        float wa, wc;                         // delta 를 A, C 가 나눠 갖는 비율
                        if (gAbdDiffMode == 1) {
                            if (pa && pc) continue;           // 둘 다 누르면 건반 정확도가 우선
                            wa = pa ? 0.0f : (pc ? 1.0f : 0.5f);
                        } else {
                            wa = 0.5f;                        // 누르든 쉬든 반씩
                        }
                        wc = 1.0f - wa;
                        auto clampAbd = [](Finger& F) {
                            const JointLimits& L = F.joints[0].limits;
                            F.joints[0].angle.y = std::clamp(F.joints[0].angle.y, L.abductionAdduction.x, L.abductionAdduction.y);
                        };
                        A.joints[0].angle.y += thumbSign * delta * wa;   // d 가 +delta*wa 만큼 변함
                        C.joints[0].angle.y -= thumbSign * delta * wc;   // d 가 +delta*wc 만큼 변함
                        clampAbd(A); clampAbd(C);
                        changed[g] = changed[g + 1] = true;
                        abdDiffFixCount++;
                    }
                }
                for (int g = 1; g < 5; g++) if (changed[g]) computeFK(h * 5 + g);
            }
        }

        // 4. 렌더링용 Vertex 배열 데이터 매핑 
        for (int fingerIdx = 0; fingerIdx < 10; fingerIdx++) {
            for (int i = 0; i < 4; i++) {
                int vIdx = (fingerIdx * 4) + i;
                vertices[vIdx].pos = hand[fingerIdx].joints[i].pos;
                if (fingerIdx == 0 || fingerIdx == 5) vertices[vIdx].color = glm::vec3(0.0f, 1.0f, 0.0f);
                else vertices[vIdx].color = (fingerIdx < 5) ? glm::vec3(1.0f, 0.5f, 0.0f) : glm::vec3(0.0f, 0.5f, 1.0f);
            }
        }

        // 4-1. 손바닥 윤곽선: 손목 -> 엄지 CMC -> 검지 -> 중지 -> 약지 -> 소지 MCP -> 손목
        for (int h = 0; h < 2; h++) {
            const uint32_t base = palmVertexOffset + h * 7;
            vertices[base].pos = wristPos[h];
            for (int f = 0; f < 5; f++) vertices[base + 1 + f].pos = hand[h * 5 + f].joints[0].pos;
            vertices[base + 6].pos = wristPos[h];
        }

        // 5. 타겟 십자선 5개 모두 정점 업데이트
        float crossSize = 0.03f;
        glm::vec3 targetColor = glm::vec3(1.0f, 0.2f, 0.2f); // 누르는 위치 시각화를 위해 붉은 계열

        for (int i = 0; i < 10; i++) {
            int vIdx = 40 + (i * 4);
            glm::vec3 tPos = smoothedTargets[i];

            // 가로선
            vertices[vIdx + 0].pos = tPos + glm::vec3(-crossSize, 0.0f, 0.0f); vertices[vIdx + 0].color = targetColor;
            vertices[vIdx + 1].pos = tPos + glm::vec3(crossSize, 0.0f, 0.0f);  vertices[vIdx + 1].color = targetColor;
            // 세로선
            vertices[vIdx + 2].pos = tPos + glm::vec3(0.0f, 0.0f, -crossSize); vertices[vIdx + 2].color = targetColor;
            vertices[vIdx + 3].pos = tPos + glm::vec3(0.0f, 0.0f, crossSize);  vertices[vIdx + 3].color = targetColor;
        }

        memcpy(vertexBufferMapped, vertices.data(), sizeof(Vertex) * vertices.size());
    }

    // 내보내기 진단 누적값 (손 하나). 왼손 값 중 좌우 방향이 있는 것(벌림, 손 좌표 옆 성분)은 오른손과 같은 뜻으로 뒤집어 센다.
    struct ExportDiag {
        long pressCount[5] = {}, missCount[5] = {};                    // 손가락별 손끝 정확도 (누른 프레임 기준)
        double errSumCm[5] = {};
        double errMaxCm = 0.0;
        long restCount[5] = {}, restMissS[5] = {}, restMissD[5] = {};
        long ovPairFrames[3] = {}, ovFlip[3] = {}, ovClose[3] = {}, ovAny[3] = {};
        double pxSum[5][2] = {}; long pxCnt[5][2] = {};
        long kcCount[5][2] = {}, kcHit[5][2] = {}, kcHitHalf[5][2] = {}; double kcErr[5][2] = {};
        double restErrS[5] = {}, restErrD[5] = {};
        std::vector<float> restErrSamples[5];
        double restAngSum[5][3] = {};      // 쉬는 프레임 관절 굽힘 평균 (deg, + = 굽힘)
        long thumbBlackCount = 0; double thumbBlackErrSumCm = 0.0;     // 엄지가 검은 건반을 누른 프레임
        std::vector<float> restTipAboveKeyCm[5]; double restTipVsTargetYCm[5] = {};               // 쉬는 손끝 높이
        std::vector<float> restReach[5]; std::vector<glm::vec2> restVsMiddle[5], restVsMiddleBoth[5]; double restAbd[5] = {};   // 쉬는 손가락 모양
        glm::dvec3 pressErrVec[5] = {}; double pressNeedSum[5] = {}, pressAngSum[5][3] = {}; long pressNeedOver[5] = {};   // 누르는 손가락
        std::vector<float> wristOverCm; long wristOverAt[5][4] = {}; double wristAboveKeyCmSum = 0.0;   // 손목 높이 진단
        long thumbHypN[2] = {}, thumbHyp[2][2] = {}, thumbHyp10[2][2] = {};   // [누름/쉼][MCP/IP] 젖힘 프레임
        std::vector<float> thumbRestClearCm;   // 쉬는 엄지 뼈대(MCP/IP/끝) 최저점의 흰 건반 윗면 위 높이 (cm)
        float prevAngles[5][3][3] = {};        // 인접 프레임 관절 각도 변화
        float maxAngleStepDeg = 0.0f; long angleStepsOver20 = 0;
        float wristXMin = 1e9f, wristXMax = -1e9f, yawMin = 1e9f, yawMax = -1e9f, rollMin = 1e9f, rollMax = -1e9f;
        long arrCount[2] = {}, arrMiss[2] = {}; double arrErr[2] = {};   // 도착: 누른 지 [0, 50) / [50, 150) ms 손끝 오차
    };

    // 양손 관절 각도와 손목 자세를 30 FPS CSV로 저장한다 (형식: IK_Handoff_Format.md).
    // 오른손 -> jointsPath / wristPath (뼈 이름 _r), 왼손 -> jointsPathL / wristPathL (뼈 이름 _l).
    // 진단 통계는 손마다 낸다: 오른손 "[Export]", 왼손 "[Export L]".
    void exportJointAnglesCsv(const std::string& jointsPath, const std::string& wristPath,
                              const std::string& jointsPathL, const std::string& wristPathL, float fps = 30.0f) {
        const float cmPerUnit = 1.0f / kIkUnitPerCm;          // IK 1 단위 = 5.11 cm
        static const char* fingerNames[5] = { "thumb", "index", "middle", "ring", "pinky" };
        static const char* jointSuffix[3] = { "01", "02", "03" };   // joints[0..2] -> _01_r, _02_r, _03_r

        std::ofstream jf(jointsPath), wf(wristPath), jfL(jointsPathL), wfL(wristPathL);
        if (!jf || !wf || !jfL || !wfL) { std::cerr << "[Export] cannot open output files" << std::endl; return; }
        for (std::ofstream* o : { &jf, &jfL }) *o << "frame,time_ms,bone,flex_deg,abd_deg,twist_deg\n" << std::fixed << std::setprecision(4);
        for (std::ofstream* o : { &wf, &wfL }) *o << "frame,time_ms,x_cm,y_cm,z_cm,yaw_deg,pitch_deg,roll_deg\n" << std::fixed << std::setprecision(4);

        std::cout << "[Export] palm " << (gUsePalm ? "on" : "off") << ", wrist rotation " << (gUseWristRotation ? "on" : "off")
                  << ", wrist depth gain " << kWristDepthGain << ", abd diff limit mode " << gAbdDiffMode
                  << " [" << kAbdDiffMinDeg << ", " << kAbdDiffMaxDeg << "] deg"
                  << ", wrist base height " << (kWristBaseY - kWhiteKeyTopY) / kIkUnitPerCm * 10.0f << " mm above white keys"
                  << ", wrist reach " << kWristReachMargin / kIkUnitPerCm * 10.0f << " mm" << std::endl;
        abdDiffFixCount = 0;

        const float innerHz = 60.0f;                                   // 화면에서 보이는 움직임과 같은 갱신 속도
        const int subSteps = static_cast<int>(innerHz / fps);          // 30 FPS 기록이면 2
        const int frames = static_cast<int>(std::ceil(songLengthMs / 1000.0f * fps));
        ExportDiag diag[2];                                            // [0] = 왼손, [1] = 오른손
        for (int f = 0; f < 10; ++f) { ikSolveCount[f] = 0; ikFailCount[f] = 0; }
        bool havePrev = false;

        // 한 프레임의 손 h 진단 누적. b = 손가락 번호 시작(왼손 0, 오른손 5), zs = 새끼 쪽 z 부호(왼손 -1, 오른손 +1).
        auto collect = [&](int h, ExportDiag& D, int frame, float timeMs) {
            const int b = h * 5;
            const float zs = (h == 1) ? 1.0f : -1.0f;
            const glm::mat3 Rt = glm::transpose(glm::mat3(wristRot[h]));

            // 손목 높이 진단: 손가락 관절(엄지 포함, 뿌리~끝) 중 가장 높은 점이 손목(hand_r / hand_l)보다 얼마나 위에 있나
            {
                float maxY = -1e9f; int maxF = 0, maxJ = 0;
                for (int f = 0; f < 5; ++f)
                    for (int j = 0; j < 4; ++j)
                        if (hand[b + f].joints[j].pos.y > maxY) { maxY = hand[b + f].joints[j].pos.y; maxF = f; maxJ = j; }
                const float over = (maxY - wristPos[h].y) * cmPerUnit;
                D.wristOverCm.push_back(over);
                if (over > 0.0f) ++D.wristOverAt[maxF][maxJ];
                D.wristAboveKeyCmSum += (wristPos[h].y - (-0.5f)) * cmPerUnit;
            }

            // 엄지 젖힘 진단: MCP / IP 가 일자(0도)보다 손등 쪽으로 젖혀진 프레임 (누름 / 쉼). UE 에서 역으로 꺾여 보이는 자세
            {
                const int k = diagPressing[b] ? 0 : 1;
                ++D.thumbHypN[k];
                for (int j = 1; j <= 2; ++j) {
                    const float flexDeg = -glm::degrees(hand[b].joints[j].angle.x);
                    if (flexDeg < 0.0f) ++D.thumbHyp[k][j - 1];
                    if (flexDeg < -10.0f) ++D.thumbHyp10[k][j - 1];
                }
            }

            // 겹침 진단: 이웃(검지~소지) 중 한쪽만 누르는 프레임에서 (a) 손끝 좌우 순서 뒤집힘, (b) 뼈대 최소 거리 < 1.0 cm
            for (int f = 1; f < 4; ++f) {
                const int a = b + f, c = b + f + 1;
                if (diagPressing[a] == diagPressing[c]) continue;
                ++D.ovPairFrames[f - 1];
                const float za = (Rt * (hand[a].joints[3].pos - wristPos[h])).z;
                const float zc = (Rt * (hand[c].joints[3].pos - wristPos[h])).z;
                const bool flipped = (za - zc) * (hand[a].rootOffset.z - hand[c].rootOffset.z) < 0.0f;
                float dmin = 1e9f;
                for (int i = 0; i < 3; ++i)
                    for (int j = 0; j < 3; ++j)
                        dmin = std::min(dmin, segmentDistance(hand[a].joints[i].pos, hand[a].joints[i + 1].pos,
                                                              hand[c].joints[j].pos, hand[c].joints[j + 1].pos));
                const float dminCm = dmin * cmPerUnit;
                if (flipped) ++D.ovFlip[f - 1];
                if (dminCm < 1.0f) ++D.ovClose[f - 1];
                if (flipped || dminCm < 1.0f) ++D.ovAny[f - 1];
            }

            // 쉬는 손가락 진단: 손끝과 (a) IK가 이번 프레임에 쫓은 보간 목표, (b) 최종 대기 목표 사이 거리
            for (int f = 0; f < 5; ++f) {
                const int i = b + f;
                if (diagPressing[i]) continue;
                const glm::vec3 tip = hand[i].joints[3].pos;
                const float eS = glm::distance(tip, diagSmoothed[i]) * cmPerUnit;
                const float eD = glm::distance(tip, diagDesired[i]) * cmPerUnit;
                ++D.restCount[f]; D.restErrS[f] += eS; D.restErrD[f] += eD;
                if (eS >= 1.0f) ++D.restMissS[f];
                if (eD >= 1.0f) ++D.restMissD[f];
                D.restErrSamples[f].push_back(eS);
                D.restTipAboveKeyCm[f].push_back((tip.y - (-0.5f)) * cmPerUnit);          // 손끝의 흰 건반 윗면 위 높이
                if (f >= 1) {   // 쉬는 손가락 모양: 뿌리->손끝 / 손가락 길이(1 = 다 폄), 중지 손끝과의 좌우·앞뒤 차, 벌림 각도
                    const float len = kSegmentCm[f][0] + kSegmentCm[f][1] + kSegmentCm[f][2];
                    D.restReach[f].push_back(glm::distance(hand[i].joints[0].pos, tip) * cmPerUnit / len);
                    const glm::vec3 d = Rt * (tip - hand[b + 2].joints[3].pos) * cmPerUnit;   // 중지 손끝 기준
                    D.restVsMiddle[f].push_back(glm::vec2(d.x, std::abs(d.z)));
                    if (!diagPressing[b + 2]) D.restVsMiddleBoth[f].push_back(glm::vec2(d.x, std::abs(d.z)));   // 중지도 쉬는 프레임
                    D.restAbd[f] += zs * glm::degrees(hand[i].joints[0].angle.y);     // + = 엄지 쪽 (양손 같은 뜻)
                }
                D.restTipVsTargetYCm[f] += (tip.y - diagDesired[i].y) * cmPerUnit;        // 최종 대기 목표보다 위(+) / 아래(-)
                for (int j = 0; j < 3; ++j) D.restAngSum[f][j] += -glm::degrees(hand[i].joints[j].angle.x);
                if (f == 0) {
                    float lowY = 1e9f;
                    for (int j = 1; j <= 3; ++j) lowY = std::min(lowY, hand[i].joints[j].pos.y);
                    D.thumbRestClearCm.push_back((lowY - (-0.5f)) * cmPerUnit);   // 흰 건반 윗면 y = -0.5
                }
            }

            // 손끝 정확도 집계: 누른 지 150 ms 이후(손가락이 도착할 시간)의 손끝-타건 지점 거리
            for (const auto& note : getActiveNotesForCurrentTime(frame / fps)) {
                if (note.hand != h || note.finger < 1 || note.finger > 5) continue;
                const int f = note.finger - 1;
                const int i = b + f;
                const float errCm = glm::distance(hand[i].joints[3].pos, pressTarget[i]) * cmPerUnit;   // 이번 프레임 타건 지점
                const float ageMs = std::fmod(timeMs, songLengthMs) - note.time_ms;
                if (ageMs < 150.0f) {   // 도착 구간: 아래 정확도 집계에서는 빼고 따로 센다
                    const int k = ageMs < 50.0f ? 0 : 1;
                    ++D.arrCount[k]; D.arrErr[k] += errCm;
                    if (errCm >= 1.0f) ++D.arrMiss[k];
                    continue;
                }
                {   // 고른 타건 깊이 분포 (건반 앞 끝 기준 cm)
                    const int c = getKeyLayout(note.pitch).isBlack ? 1 : 0;
                    D.pxSum[f][c] += (pressTarget[i].x - (c ? kBlackKeyFrontX : kWhiteKeyFrontX)) * cmPerUnit; ++D.pxCnt[f][c];
                }
                {   // 누르는 손가락 진단: 손 좌표계 오차 성분(손끝 - 목표, 옆 + = 새끼 쪽), 뿌리->목표 거리 / 손가락 길이(1 이상이면 닿을 수 없음)
                    glm::vec3 d = Rt * (hand[i].joints[3].pos - pressTarget[i]) * cmPerUnit;
                    d.z *= zs;
                    D.pressErrVec[f] += glm::dvec3(d);
                    const float len = (kSegmentCm[f][0] + kSegmentCm[f][1] + kSegmentCm[f][2]);
                    const float need = glm::distance(hand[i].joints[0].pos, pressTarget[i]) * cmPerUnit / len;
                    D.pressNeedSum[f] += need;
                    if (need > 0.95f) ++D.pressNeedOver[f];
                    for (int j = 0; j < 3; ++j) D.pressAngSum[f][j] += -glm::degrees(hand[i].joints[j].angle.x);
                }
                ++D.pressCount[f];
                if (errCm >= 1.0f) ++D.missCount[f];
                D.errSumCm[f] += errCm;
                D.errMaxCm = std::max(D.errMaxCm, (double)errCm);
                if (f == 0 && getKeyLayout(note.pitch).isBlack) { ++D.thumbBlackCount; D.thumbBlackErrSumCm += errCm; }
                {   // 손가락 x 건반 색 별 도달률 (0 = 흰, 1 = 검은)
                    const int c = getKeyLayout(note.pitch).isBlack ? 1 : 0;
                    ++D.kcCount[f][c]; D.kcErr[f][c] += errCm;
                    if (errCm < 1.0f) ++D.kcHit[f][c];
                    if (errCm < 0.5f) ++D.kcHitHalf[f][c];
                }
            }
        };

        // 한 프레임의 손 h CSV 행. IK 왼손은 오른손을 z 로 뒤집은 거울상이다: 굽힘(z축 회전)은 부호가 같고
        // 벌림(y축)·비틀림(x축)은 반대다. 그래서 왼손은 둘을 뒤집어 오른손 CSV 와 같은 해부학 부호(abd + = 엄지 쪽)로 쓴다.
        // 손목 yaw / roll 은 wristRotation() 이 이미 손마다 해부학 부호로 다루므로 그대로, 위치는 양손 모두 IK 축 그대로.
        auto writeRows = [&](int h, ExportDiag& D, std::ofstream& jo, std::ofstream& wo, int frame, float timeMs) {
            const int b = h * 5;
            const float zs = (h == 1) ? 1.0f : -1.0f;
            const char* side = (h == 1) ? "_r," : "_l,";
            for (int f = 0; f < 5; ++f) {
                const Finger& finger = hand[b + f];            // 엄지 -> 소지
                for (int j = 0; j < 3; ++j) {                  // joints[3] 은 손가락 끝이라 각도가 없다
                    const glm::vec3& a = finger.joints[j].angle;   // 라디안
                    // MetaHuman 기준 자세 대비 변화량으로 쓴다 (임포터: UE 각도 = 기준 자세 + CSV 각도)
                    const float deg[3] = { -glm::degrees(a.x) - finger.refFlexDeg[j],   // IK 는 굴곡을 음수로 저장 -> 닫힘이 + 가 되게 부호 반전
                                           zs * (glm::degrees(a.y) - (j == 0 ? finger.refAbdDeg : 0.0f)),
                                           zs * glm::degrees(a.z) };
                    jo << frame << ',' << timeMs << ',' << fingerNames[f] << '_' << jointSuffix[j] << side
                       << deg[0] << ',' << deg[1] << ',' << deg[2] << '\n';
                    for (int k = 0; k < 3; ++k) {
                        if (havePrev) {
                            const float step = std::abs(deg[k] - D.prevAngles[f][j][k]);
                            D.maxAngleStepDeg = std::max(D.maxAngleStepDeg, step);
                            if (step > 20.0f) ++D.angleStepsOver20;
                        }
                        D.prevAngles[f][j][k] = deg[k];
                    }
                }
            }
            // 손목: 진짜 손목 위치와 회전. 회전은 운지법과 같은 해부학 부호(yaw + = 새끼 쪽, roll + = 엄지 쪽 들림),
            // pitch 는 아직 없다. IK 축(x 앞뒤, y 높이, z 좌우) 그대로이며 UE 축 변환은 임포터 몫이다.
            const glm::vec3& w = wristPos[h];
            wo << frame << ',' << timeMs << ','
               << w.x * cmPerUnit << ','
               << w.y * cmPerUnit << ','
               << w.z * cmPerUnit << ','
               << wristYawDeg[h] << ",0," << wristRollDeg[h] << '\n';
            D.wristXMin = std::min(D.wristXMin, w.x); D.wristXMax = std::max(D.wristXMax, w.x);
            D.yawMin = std::min(D.yawMin, wristYawDeg[h]); D.yawMax = std::max(D.yawMax, wristYawDeg[h]);
            D.rollMin = std::min(D.rollMin, wristRollDeg[h]); D.rollMax = std::max(D.rollMax, wristRollDeg[h]);
        };

        std::cout << "[Export] start: " << frames + 1 << " frames (Debug build is slow, use Release)" << std::endl;
        for (int frame = 0; frame <= frames; ++frame) {
            if (frame % 30 == 0) glfwPollEvents();                     // 계산 중에도 창이 "응답 없음"이 되지 않게 한다
            if (frame % 300 == 0) {                                    // 곡 10초마다 진행률 출력
                std::cout << "[Export] " << frame << "/" << frames + 1 << " (" << frame * 100 / (frames + 1) << "%)" << std::endl;
            }
            for (int s = 0; s < subSteps; ++s) {                       // 마지막 서브스텝이 정확히 frame/fps 시각이 되게 한다
                const float t = std::max(0.0f, (frame * subSteps - (subSteps - 1) + s) / innerHz);
                updateJacobianKinematics(t, getActiveNotesForCurrentTime(t), getUpcomingNotes(t, kLookaheadMs));
            }
            const float timeMs = frame * 1000.0f / fps;
            for (int h = 1; h >= 0; --h) collect(h, diag[h], frame, timeMs);
            writeRows(1, diag[1], jf, wf, frame, timeMs);
            writeRows(0, diag[0], jfL, wfL, frame, timeMs);
            havePrev = true;
        }
        std::cout << "[Export] wrote " << frames + 1 << " frames to " << jointsPath << " (right), " << jointsPathL << " (left)" << std::endl;
        printExportDiag(diag[1], 1, cmPerUnit);
        printExportDiag(diag[0], 0, cmPerUnit);
    }

    // 손 하나의 내보내기 진단 출력. 오른손 줄은 "[Export] ", 왼손 줄은 "[Export L] " 로 시작한다.
    void printExportDiag(ExportDiag& D, int h, float cmPerUnit) {
        static const char* fingerNames[5] = { "thumb", "index", "middle", "ring", "pinky" };
        const char* P = (h == 1) ? "[Export] " : "[Export L] ";
        long pressAll = 0; double errAll = 0.0;
        for (int f = 0; f < 5; ++f) {
            if (D.pressCount[f] == 0) continue;
            pressAll += D.pressCount[f]; errAll += D.errSumCm[f];
            std::cout << std::fixed << P << fingerNames[f] << ": tip error >= 1 cm "
                      << std::setprecision(1) << 100.0 * D.missCount[f] / D.pressCount[f] << "% , mean "
                      << std::setprecision(2) << D.errSumCm[f] / D.pressCount[f] << " cm (" << D.pressCount[f] << " pressed frames)" << std::endl;
        }
        for (int f = 0; f < 5; ++f) {
            if (D.restCount[f] == 0) continue;
            auto& v = D.restErrSamples[f];
            std::sort(v.begin(), v.end());
            std::cout << std::fixed << std::setprecision(2) << P << "REST " << fingerNames[f]
                      << ": vs IK target mean " << D.restErrS[f] / D.restCount[f] << " cm, median " << v[v.size() / 2]
                      << " cm, p90 " << v[v.size() * 9 / 10] << " cm, >=1cm " << std::setprecision(1) << 100.0 * D.restMissS[f] / D.restCount[f]
                      << "% | vs final rest target mean " << std::setprecision(2) << D.restErrD[f] / D.restCount[f]
                      << " cm, >=1cm " << std::setprecision(1) << 100.0 * D.restMissD[f] / D.restCount[f] << "% (" << D.restCount[f] << " frames)"
                      << " | flex deg j0/j1/j2 " << D.restAngSum[f][0] / D.restCount[f] << " / " << D.restAngSum[f][1] / D.restCount[f]
                      << " / " << D.restAngSum[f][2] / D.restCount[f] << std::endl;
        }
        for (int f = 0; f < 5; ++f) {
            if (!D.restTipAboveKeyCm[f].empty()) {
                auto v = D.restTipAboveKeyCm[f];
                std::sort(v.begin(), v.end());
                std::cout << std::fixed << std::setprecision(2) << P << "REST height " << fingerNames[f] << ": tip above white key top median "
                          << v[v.size() / 2] << " cm, p10 " << v[v.size() / 10] << ", p90 " << v[v.size() * 9 / 10]
                          << " | tip vs rest target height mean " << D.restTipVsTargetYCm[f] / v.size() << " cm" << std::endl;
            }
            if (!D.restReach[f].empty()) {
                auto r = D.restReach[f];
                std::sort(r.begin(), r.end());
                std::vector<float> fx, sz;
                for (const auto& v : D.restVsMiddle[f]) { fx.push_back(v.x); sz.push_back(v.y); }
                std::sort(fx.begin(), fx.end()); std::sort(sz.begin(), sz.end());
                long straight = 0; for (float x : r) if (x > 0.9f) ++straight;
                const size_t n = r.size();
                std::cout << std::fixed << std::setprecision(2) << P << "REST shape " << fingerNames[f] << ": root->tip / length median "
                          << r[n / 2] << ", p90 " << r[n * 9 / 10] << ", > 0.9 " << std::setprecision(1) << 100.0 * straight / n
                          << "% | vs middle tip: fwd median " << std::setprecision(2) << fx[n / 2] << " p90 " << fx[n * 9 / 10]
                          << " cm, side gap median " << sz[n / 2] << " p90 " << sz[n * 9 / 10] << " cm | abd mean "
                          << std::setprecision(1) << D.restAbd[f] / n << " deg";
                if (D.restVsMiddleBoth[f].size() > 10) {
                    std::vector<float> g; for (const auto& v : D.restVsMiddleBoth[f]) g.push_back(v.y);
                    std::sort(g.begin(), g.end());
                    std::cout << std::setprecision(2) << " | middle also resting (" << g.size() << "): side gap median " << g[g.size() / 2] << " p90 " << g[g.size() * 9 / 10] << " cm";
                }
                std::cout << std::endl;
            }
            if (D.pressCount[f] > 0) {
                const double n = D.pressCount[f];
                std::cout << std::fixed << std::setprecision(2) << P << "PRESS " << fingerNames[f] << ": tip - target (hand frame) fwd "
                          << D.pressErrVec[f].x / n << " / up " << D.pressErrVec[f].y / n << " / side " << D.pressErrVec[f].z / n
                          << " cm | root->target / finger length mean " << D.pressNeedSum[f] / n << ", > 0.95 " << std::setprecision(1)
                          << 100.0 * D.pressNeedOver[f] / n << "% | flex deg j0/j1/j2 " << D.pressAngSum[f][0] / n << " / "
                          << D.pressAngSum[f][1] / n << " / " << D.pressAngSum[f][2] / n << std::endl;
            }
        }
        if (!D.wristOverCm.empty()) {
            auto v = D.wristOverCm;
            std::sort(v.begin(), v.end());
            long over = 0; for (float c : v) if (c > 0.0f) ++over;
            int bf = 0, bj = 0;
            for (int f = 0; f < 5; ++f) for (int j = 0; j < 4; ++j) if (D.wristOverAt[f][j] > D.wristOverAt[bf][bj]) { bf = f; bj = j; }
            static const char* jointNames[4] = { "root", "joint1", "joint2", "tip" };
            std::cout << std::fixed << std::setprecision(2) << P << "WRIST height: wrist above white key top mean "
                      << D.wristAboveKeyCmSum / v.size() << " cm | highest finger point above wrist: median " << v[v.size() / 2]
                      << " cm, p90 " << v[v.size() * 9 / 10] << ", max " << v.back() << " cm, frames above wrist "
                      << std::setprecision(1) << 100.0 * over / v.size() << "% (most often " << fingerNames[bf] << " " << jointNames[bj] << ")" << std::endl;
        }
        for (int k = 0; k < 2; ++k) {
            const double n = std::max(1L, D.thumbHypN[k]);
            std::cout << std::fixed << std::setprecision(1) << P << "THUMB hyperextension (" << (k ? "rest" : "press")
                      << ", " << D.thumbHypN[k] << " frames): MCP < 0 " << 100.0 * D.thumbHyp[k][0] / n << "% (< -10 "
                      << 100.0 * D.thumbHyp10[k][0] / n << "%), IP < 0 " << 100.0 * D.thumbHyp[k][1] / n << "% (< -10 "
                      << 100.0 * D.thumbHyp10[k][1] / n << "%)" << std::endl;
        }
        if (!D.thumbRestClearCm.empty()) {   // 스키닝 엄지 살 두께보다 낮으면 흰 건반 속으로 파묻혀 보인다
            auto& v = D.thumbRestClearCm;
            std::sort(v.begin(), v.end());
            double sum = 0.0; long under = 0;
            for (float c : v) { sum += c; if (c < kThumbSkinCm) ++under; }
            std::cout << std::fixed << std::setprecision(2) << P << "REST thumb clearance (lowest bone point above white key top): mean "
                      << sum / v.size() << " cm, min " << v.front() << ", p10 " << v[v.size() / 10] << ", median " << v[v.size() / 2]
                      << " cm, < skin " << kThumbSkinCm << " cm " << std::setprecision(1) << 100.0 * under / v.size() << "%" << std::endl;
        }
        for (int f = 0; f < 5; ++f)
            for (int c = 0; c < 2; ++c) {
                if (D.kcCount[f][c] == 0) continue;
                std::cout << std::fixed << P << "KEY " << fingerNames[f] << (c ? " black" : " white")
                          << ": <1cm " << std::setprecision(1) << 100.0 * D.kcHit[f][c] / D.kcCount[f][c]
                          << "%, <0.5cm " << 100.0 * D.kcHitHalf[f][c] / D.kcCount[f][c]
                          << "%, mean " << std::setprecision(2) << D.kcErr[f][c] / D.kcCount[f][c]
                          << " cm (" << D.kcCount[f][c] << " frames), press depth from key front "
                          << (D.pxCnt[f][c] ? D.pxSum[f][c] / D.pxCnt[f][c] : 0.0) << " cm" << std::endl;
            }
        {
            const char* pairNames[3] = { "index-middle", "middle-ring", "ring-pinky" };
            long pf = 0, pa = 0;
            for (int k = 0; k < 3; ++k) {
                pf += D.ovPairFrames[k]; pa += D.ovAny[k];
                std::cout << std::fixed << std::setprecision(1) << P << "OVERLAP " << pairNames[k]
                          << " (one pressing): tips flipped " << 100.0 * D.ovFlip[k] / std::max(1L, D.ovPairFrames[k])
                          << "%, bones < 1.0 cm " << 100.0 * D.ovClose[k] / std::max(1L, D.ovPairFrames[k])
                          << "%, either " << 100.0 * D.ovAny[k] / std::max(1L, D.ovPairFrames[k]) << "% (" << D.ovPairFrames[k] << " frames)" << std::endl;
            }
            std::cout << P << "OVERLAP total: " << std::setprecision(1) << 100.0 * pa / std::max(1L, pf) << "% of " << pf << " one-pressing neighbour frames" << std::endl;
        }
        for (int k = 0; k < 2; ++k)
            if (D.arrCount[k])
                std::cout << std::fixed << std::setprecision(2) << P << "ARRIVE " << (k ? "50-150" : "0-50") << " ms after onset: tip error mean "
                          << D.arrErr[k] / D.arrCount[k] << " cm, >= 1 cm " << std::setprecision(1) << 100.0 * D.arrMiss[k] / D.arrCount[k]
                          << "% (" << D.arrCount[k] << " frames)" << std::endl;
        long solves = 0, fails = 0;
        for (int f = h * 5; f < h * 5 + 5; ++f) { solves += ikSolveCount[f]; fails += ikFailCount[f]; }
        std::cout << std::fixed << std::setprecision(2)
                  << P << "tip error all fingers: mean " << (pressAll ? errAll / pressAll : 0.0) << " cm, max " << D.errMaxCm << " cm\n"
                  << P << "thumb on black key: mean " << (D.thumbBlackCount ? D.thumbBlackErrSumCm / D.thumbBlackCount : 0.0)
                  << " cm (" << D.thumbBlackCount << " frames)\n"
                  << P << "IK not converged in 40 iterations: " << std::setprecision(1) << (solves ? 100.0 * fails / solves : 0.0)
                  << "% of " << solves << (h == 1 ? " right-hand solves\n" : " left-hand solves\n");
        if (h == 1) std::cout << P << "abd diff limit fixes (both hands, 60 Hz steps): " << abdDiffFixCount << "\n";
        std::cout << P << "max joint angle change between frames: " << D.maxAngleStepDeg << " deg (" << D.angleStepsOver20 << " steps > 20 deg)\n"
                  << std::setprecision(2)
                  << P << "wrist x (depth) range: " << D.wristXMin * cmPerUnit << " ~ " << D.wristXMax * cmPerUnit << " cm ("
                  << (D.wristXMax - D.wristXMin) * cmPerUnit << " cm), yaw " << D.yawMin << " ~ " << D.yawMax << ", roll " << D.rollMin << " ~ " << D.rollMax << " deg"
                  << std::endl;
    }

    void drawFrame() {
        vkWaitForFences(device, 1, &inFlightFences[currentFrame], VK_TRUE, UINT64_MAX);

        uint32_t imageIndex;
        VkResult result = vkAcquireNextImageKHR(device, swapChain, UINT64_MAX, imageAvailableSemaphores[currentFrame], VK_NULL_HANDLE, &imageIndex);

        if (result == VK_ERROR_OUT_OF_DATE_KHR) {
            recreateSwapChain();
            return;
        }
        else if (result != VK_SUCCESS && result != VK_SUBOPTIMAL_KHR) {
            throw std::runtime_error("failed to acquire swap chain image!");
        }

        //updateFABRIKinematics(time);
        static auto startTime = std::chrono::high_resolution_clock::now();
        auto currentTime = std::chrono::high_resolution_clock::now();
        float time = std::chrono::duration<float, std::chrono::seconds::period>(currentTime - startTime).count();

        std::vector<NoteEvent> currentNotes = getActiveNotesForCurrentTime(time);

		updateJacobianKinematics(time, currentNotes, getUpcomingNotes(time, kLookaheadMs));
        updateUniformBuffer(currentFrame, time);

        vkResetFences(device, 1, &inFlightFences[currentFrame]);

        vkResetCommandBuffer(commandBuffers[currentFrame], /*VkCommandBufferResetFlagBits*/ 0);
        recordCommandBuffer(commandBuffers[currentFrame], imageIndex);

        VkSubmitInfo submitInfo{};
        submitInfo.sType = VK_STRUCTURE_TYPE_SUBMIT_INFO;

        VkSemaphore waitSemaphores[] = { imageAvailableSemaphores[currentFrame] };
        VkPipelineStageFlags waitStages[] = { VK_PIPELINE_STAGE_COLOR_ATTACHMENT_OUTPUT_BIT };
        submitInfo.waitSemaphoreCount = 1;
        submitInfo.pWaitSemaphores = waitSemaphores;
        submitInfo.pWaitDstStageMask = waitStages;

        submitInfo.commandBufferCount = 1;
        submitInfo.pCommandBuffers = &commandBuffers[currentFrame];

        VkSemaphore signalSemaphores[] = { renderFinishedSemaphores[imageIndex] };
        submitInfo.signalSemaphoreCount = 1;
        submitInfo.pSignalSemaphores = signalSemaphores;

        if (vkQueueSubmit(graphicsQueue, 1, &submitInfo, inFlightFences[currentFrame]) != VK_SUCCESS) {
            throw std::runtime_error("failed to submit draw command buffer!");
        }

        VkPresentInfoKHR presentInfo{};
        presentInfo.sType = VK_STRUCTURE_TYPE_PRESENT_INFO_KHR;

        presentInfo.waitSemaphoreCount = 1;
        presentInfo.pWaitSemaphores = signalSemaphores;

        VkSwapchainKHR swapChains[] = { swapChain };
        presentInfo.swapchainCount = 1;
        presentInfo.pSwapchains = swapChains;

        presentInfo.pImageIndices = &imageIndex;

        result = vkQueuePresentKHR(presentQueue, &presentInfo);

        if (result == VK_ERROR_OUT_OF_DATE_KHR || result == VK_SUBOPTIMAL_KHR || framebufferResized) {
            framebufferResized = false;
            recreateSwapChain();
        }
        else if (result != VK_SUCCESS) {
            throw std::runtime_error("failed to present swap chain image!");
        }

        currentFrame = (currentFrame + 1) % MAX_FRAMES_IN_FLIGHT;
    }

    VkShaderModule createShaderModule(const std::vector<char>& code) {
        VkShaderModuleCreateInfo createInfo{};
        createInfo.sType = VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO;
        createInfo.codeSize = code.size();
        createInfo.pCode = reinterpret_cast<const uint32_t*>(code.data());

        VkShaderModule shaderModule;
        if (vkCreateShaderModule(device, &createInfo, nullptr, &shaderModule) != VK_SUCCESS) {
            throw std::runtime_error("failed to create shader module!");
        }

        return shaderModule;
    }

    VkSurfaceFormatKHR chooseSwapSurfaceFormat(const std::vector<VkSurfaceFormatKHR>& availableFormats) {
        for (const auto& availableFormat : availableFormats) {
            if (availableFormat.format == VK_FORMAT_B8G8R8A8_SRGB && availableFormat.colorSpace == VK_COLOR_SPACE_SRGB_NONLINEAR_KHR) {
                return availableFormat;
            }
        }

        return availableFormats[0];
    }

    VkPresentModeKHR chooseSwapPresentMode(const std::vector<VkPresentModeKHR>& availablePresentModes) {
        for (const auto& availablePresentMode : availablePresentModes) {
            if (availablePresentMode == VK_PRESENT_MODE_MAILBOX_KHR) {
                return availablePresentMode;
            }
        }

        return VK_PRESENT_MODE_FIFO_KHR;
    }

    VkExtent2D chooseSwapExtent(const VkSurfaceCapabilitiesKHR& capabilities) {
        if (capabilities.currentExtent.width != std::numeric_limits<uint32_t>::max()) {
            return capabilities.currentExtent;
        }
        else {
            int width, height;
            glfwGetFramebufferSize(window, &width, &height);

            VkExtent2D actualExtent = {
                static_cast<uint32_t>(width),
                static_cast<uint32_t>(height)
            };

            actualExtent.width = std::clamp(actualExtent.width, capabilities.minImageExtent.width, capabilities.maxImageExtent.width);
            actualExtent.height = std::clamp(actualExtent.height, capabilities.minImageExtent.height, capabilities.maxImageExtent.height);

            return actualExtent;
        }
    }

    SwapChainSupportDetails querySwapChainSupport(VkPhysicalDevice device) {
        SwapChainSupportDetails details;

        vkGetPhysicalDeviceSurfaceCapabilitiesKHR(device, surface, &details.capabilities);

        uint32_t formatCount;
        vkGetPhysicalDeviceSurfaceFormatsKHR(device, surface, &formatCount, nullptr);

        if (formatCount != 0) {
            details.formats.resize(formatCount);
            vkGetPhysicalDeviceSurfaceFormatsKHR(device, surface, &formatCount, details.formats.data());
        }

        uint32_t presentModeCount;
        vkGetPhysicalDeviceSurfacePresentModesKHR(device, surface, &presentModeCount, nullptr);

        if (presentModeCount != 0) {
            details.presentModes.resize(presentModeCount);
            vkGetPhysicalDeviceSurfacePresentModesKHR(device, surface, &presentModeCount, details.presentModes.data());
        }

        return details;
    }

    bool isDeviceSuitable(VkPhysicalDevice device) {
        QueueFamilyIndices indices = findQueueFamilies(device);

        bool extensionsSupported = checkDeviceExtensionSupport(device);

        bool swapChainAdequate = false;
        if (extensionsSupported) {
            SwapChainSupportDetails swapChainSupport = querySwapChainSupport(device);
            swapChainAdequate = !swapChainSupport.formats.empty() && !swapChainSupport.presentModes.empty();
        }

        return indices.isComplete() && extensionsSupported && swapChainAdequate;
    }

    bool checkDeviceExtensionSupport(VkPhysicalDevice device) {
        uint32_t extensionCount;
        vkEnumerateDeviceExtensionProperties(device, nullptr, &extensionCount, nullptr);

        std::vector<VkExtensionProperties> availableExtensions(extensionCount);
        vkEnumerateDeviceExtensionProperties(device, nullptr, &extensionCount, availableExtensions.data());

        std::set<std::string> requiredExtensions(deviceExtensions.begin(), deviceExtensions.end());

        for (const auto& extension : availableExtensions) {
            requiredExtensions.erase(extension.extensionName);
        }

        return requiredExtensions.empty();
    }

    QueueFamilyIndices findQueueFamilies(VkPhysicalDevice device) {
        QueueFamilyIndices indices;

        uint32_t queueFamilyCount = 0;
        vkGetPhysicalDeviceQueueFamilyProperties(device, &queueFamilyCount, nullptr);

        std::vector<VkQueueFamilyProperties> queueFamilies(queueFamilyCount);
        vkGetPhysicalDeviceQueueFamilyProperties(device, &queueFamilyCount, queueFamilies.data());

        int i = 0;
        for (const auto& queueFamily : queueFamilies) {
            if (queueFamily.queueFlags & VK_QUEUE_GRAPHICS_BIT) {
                indices.graphicsFamily = i;
            }

            VkBool32 presentSupport = false;
            vkGetPhysicalDeviceSurfaceSupportKHR(device, i, surface, &presentSupport);

            if (presentSupport) {
                indices.presentFamily = i;
            }

            if (indices.isComplete()) {
                break;
            }

            i++;
        }

        return indices;
    }

    std::vector<const char*> getRequiredExtensions() {
        uint32_t glfwExtensionCount = 0;
        const char** glfwExtensions;
        glfwExtensions = glfwGetRequiredInstanceExtensions(&glfwExtensionCount);

        std::vector<const char*> extensions(glfwExtensions, glfwExtensions + glfwExtensionCount);

        if (enableValidationLayers) {
            extensions.push_back(VK_EXT_DEBUG_UTILS_EXTENSION_NAME);
        }

        return extensions;
    }

    bool checkValidationLayerSupport() {
        uint32_t layerCount;
        vkEnumerateInstanceLayerProperties(&layerCount, nullptr);

        std::vector<VkLayerProperties> availableLayers(layerCount);
        vkEnumerateInstanceLayerProperties(&layerCount, availableLayers.data());

        for (const char* layerName : validationLayers) {
            bool layerFound = false;

            for (const auto& layerProperties : availableLayers) {
                if (strcmp(layerName, layerProperties.layerName) == 0) {
                    layerFound = true;
                    break;
                }
            }

            if (!layerFound) {
                return false;
            }
        }

        return true;
    }

    static std::vector<char> readFile(const std::string& filename) {
        std::ifstream file(filename, std::ios::ate | std::ios::binary);

        if (!file.is_open()) {
            throw std::runtime_error("failed to open file!");
        }

        size_t fileSize = (size_t)file.tellg();
        std::vector<char> buffer(fileSize);

        file.seekg(0);
        file.read(buffer.data(), fileSize);

        file.close();

        return buffer;
    }

    static VKAPI_ATTR VkBool32 VKAPI_CALL debugCallback(VkDebugUtilsMessageSeverityFlagBitsEXT messageSeverity, VkDebugUtilsMessageTypeFlagsEXT messageType, const VkDebugUtilsMessengerCallbackDataEXT* pCallbackData, void* pUserData) {
        std::cerr << "validation layer: " << pCallbackData->pMessage << std::endl;

        return VK_FALSE;
    }
};

int main() {
    HelloTriangleApplication app;

    try {
        app.run();
    }
    catch (const std::exception& e) {
        std::cerr << e.what() << std::endl;
        return EXIT_FAILURE;
    }

    return EXIT_SUCCESS;
}

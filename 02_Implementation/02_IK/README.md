# Vulkan IK Tutorial Program

이 프로젝트는 Vulkan API를 사용하여 구현한 Inverse Kinematics(IK) Tutorial 프로그램입니다. 저장소 용량 최적화와 이식성을 위해 Vulkan SDK는 포함되어 있지 않으며, 환경 변수를 통해 로컬 SDK를 참조합니다.

This project is a Inverse Kinematics(IK) Tutorial program using the Vulkan API. To optimize storage space and portability, the Vulkan SDK is not included, and the local SDK is referenced via environment variables.

---

## IK CSV 만 만들기 (Vulkan SDK 불필요)

IK 연산은 `src/ik_core.hpp` 에 있고 Vulkan · GLFW 를 쓰지 않습니다. 실행 파일은 두 개입니다.

| 실행 파일 | 소스 | 필요한 것 | 하는 일 |
|---|---|---|---|
| `ik_export` | `src/ik_export.cpp` | CMake, C++ 컴파일러 (GLM 은 CMake 가 받음) | 화면 없이 양손 IK CSV 를 쓴다 |
| `Vulkan_IK_Tutorial` | `src/Vulkan_IK_Tutorial.cpp` | 위 + Vulkan SDK | `IkCore` 를 상속해 화면에 그린다 |

```
cmake -S . -B build && cmake --build build --config Release --target ik_export
./build/Release/ik_export.exe --out <폴더> --name deb_clai
```

- Vulkan SDK 가 없으면 CMake 가 화면 앱을 건너뛰고 `ik_export` 만 만듭니다(`-DPH_BUILD_VIEWER=OFF` 로 직접 끌 수도 있음).
- 인자: `--fingering <운지 CSV>`, `--out <폴더>`, `--name <이름>` (`<이름>_joints.csv`, `<이름>_wrist.csv`, `<이름>_L_joints.csv`, `<이름>_L_wrist.csv`).
  `--name` 을 빼면 화면 앱과 같은 `ik_joints.csv` 등으로 씁니다.
- IK 설정은 화면 앱과 같은 환경 변수(`PH_IK_DUAL`, `PH_LOOKAHEAD_MS`, `PH_WRIST_HEIGHT_MM` 등)로 바꿉니다. 결과는 화면 앱의 `PH_EXPORT_CSV=1` 내보내기와 바이트 단위로 같습니다.
- **사용 설명서: [`IK_Export_Manual.md`](IK_Export_Manual.md)** (빌드, 인자, 환경 변수, 출력 확인, 다른 곡, 문제 해결)

아래 Vulkan SDK 준비는 화면 앱을 빌드할 때만 필요합니다.

---

## 🛠 Prerequisites (사전 준비) - Korean

### 1. Vulkan SDK 설치
* [Vulkan 공식 사이트 (LunarG)](https://vulkan.lunarg.com/sdk/home)에서 OS에 맞는 최신 버전을 다운로드하여 설치합니다.
* 설치 시 기본 경로를 사용하는 것을 권장합니다.

### 2. 환경 변수 확인
설치가 완료되면 시스템 환경 변수에 `VULKAN_SDK`가 자동으로 등록됩니다. 터미널(CMD)에서 아래 명령어로 확인 가능합니다:
```bash
echo %VULKAN_SDK%

```

> **참고:** 경로가 출력되지 않는다면, SDK 설치 폴더를 직접 시스템 환경 변수 `VULKAN_SDK`로 등록해야 합니다.

### 3. Visual Studio 프로젝트 설정

본 프로젝트는 절대 경로 대신 **매크로(Macro)**를 사용하여 어디서든 즉시 빌드가 가능합니다:

* **Include:** `$(VULKAN_SDK)\Include`
* **Library:** `$(VULKAN_SDK)\Lib`
* **Linker Input:** `vulkan-1.lib`

---

## 🛠 Prerequisites - English

This project requires the **Vulkan SDK**. To keep the repository lightweight and portable, the SDK files are not included directly. Please follow the steps below to set up your environment.

### 1. Install Vulkan SDK

* Download and install the latest version of the Vulkan SDK from the [LunarG Official Website](https://vulkan.lunarg.com/sdk/home).
* It is highly recommended to use the default installation path.

### 2. Verify Environment Variables

After installation, verify that the `VULKAN_SDK` environment variable is set by running the following command in your terminal (CMD):

```bash
echo %VULKAN_SDK%

```

> **Note:** If the path does not appear, you must manually set the `VULKAN_SDK` system environment variable to your SDK installation folder.

### 3. Visual Studio Configuration

This project uses **Macros** instead of absolute paths for seamless collaboration:

* **Include Directories:** `$(VULKAN_SDK)\Include`
* **Library Directories:** `$(VULKAN_SDK)\Lib`
* **Linker Input:** `vulkan-1.lib`

---

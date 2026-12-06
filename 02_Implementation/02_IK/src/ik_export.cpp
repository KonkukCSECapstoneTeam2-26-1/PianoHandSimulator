// ik_export.cpp — 화면 없이 IK 를 풀어 UE 용 양손 CSV 를 만드는 실행 파일 (Vulkan SDK 불필요)
//
// 사용법:
//   ik_export [--fingering <운지 CSV>] [--out <폴더>] [--name <이름>]
//
//   --fingering  01_Fingering 의 UE5 DataTable CSV. 생략하면 PH_FINGERING_CSV, 그것도 없으면
//                01_Fingering/results/ue5/deb_clai_polyphonic_result_datatable.csv (소스 위치 기준)
//   --out        CSV 를 쓸 폴더 (없으면 만든다). 생략하면 현재 폴더
//   --name       파일 이름 앞부분. 생략하면 화면 앱과 같은 ik_joints.csv, ik_wrist.csv, ik_joints_L.csv, ik_wrist_L.csv
//                --name deb_clai -> deb_clai_joints.csv, deb_clai_wrist.csv, deb_clai_L_joints.csv, deb_clai_L_wrist.csv
//
// IK 설정은 화면 앱과 같은 환경 변수(PH_IK_DUAL, PH_LOOKAHEAD_MS 등)로 바꾼다. 결과는 화면 앱의
// PH_EXPORT_CSV=1 내보내기와 바이트 단위로 같다.
#include "ik_core.hpp"

namespace {

class IkExporter : public IkCore {
public:
    void run(const std::string& joints, const std::string& wrist, const std::string& jointsL, const std::string& wristL) {
        initHand();
        initPianoKeyboard();
        exportJointAnglesCsv(joints, wrist, jointsL, wristL);
    }
};

void printUsage() {
    std::cerr << "usage: ik_export [--fingering <csv>] [--out <dir>] [--name <prefix>]" << std::endl;
}

}  // namespace

int main(int argc, char** argv) {
    std::string fingering, outDir = ".", name;
    for (int i = 1; i < argc; ++i) {
        const std::string a = argv[i];
        if ((a == "--fingering" || a == "--out" || a == "--name") && i + 1 < argc) {
            const std::string v = argv[++i];
            if (a == "--fingering") fingering = v;
            else if (a == "--out") outDir = v;
            else name = v;
        }
        else if (a == "-h" || a == "--help") { printUsage(); return 0; }
        else { std::cerr << "unknown argument: " << a << std::endl; printUsage(); return 2; }
    }

    if (fingering.empty()) {
        const char* env = std::getenv("PH_FINGERING_CSV");
        fingering = env ? env : kFingeringCsvPath;
    }
    // 화면 앱은 운지 CSV 를 못 읽으면 모의 데이터로 대신하지만, 내보내기 전용은 잘못된 CSV 를 만들지 않도록 멈춘다.
    // (initNoteData 대신 직접 읽는다. 노트는 손 초기화와 무관하고, 건반 범위는 노트를 읽은 뒤 정해진다)
    if (!loadFingeringCsv(fingering)) {
        std::cerr << "[ik_export] cannot load fingering CSV: " << fingering << std::endl;
        return 1;
    }

    try {
        std::filesystem::create_directories(outDir);
    }
    catch (const std::exception& e) {
        std::cerr << "[ik_export] cannot create output folder " << outDir << ": " << e.what() << std::endl;
        return 1;
    }
    const std::filesystem::path dir(outDir);
    const std::string r = name.empty() ? "ik" : name;
    const std::string l = name.empty() ? "" : name + "_L";
    auto path = [&](const std::string& prefix, const std::string& kind, const std::string& suffix) {
        return (dir / (prefix + "_" + kind + suffix + ".csv")).string();
    };
    const std::string joints = path(r, "joints", ""), wrist = path(r, "wrist", "");
    const std::string jointsL = name.empty() ? path(r, "joints", "_L") : path(l, "joints", "");
    const std::string wristL = name.empty() ? path(r, "wrist", "_L") : path(l, "wrist", "");

    IkExporter exporter;
    exporter.run(joints, wrist, jointsL, wristL);

    for (const auto& p : { joints, wrist, jointsL, wristL }) {
        if (!std::filesystem::exists(p) || std::filesystem::file_size(p) == 0) {
            std::cerr << "[ik_export] output missing: " << p << std::endl;
            return 1;
        }
    }
    return 0;
}

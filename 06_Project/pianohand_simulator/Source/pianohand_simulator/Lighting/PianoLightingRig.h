// Play-time lighting presets: key / fill / rim lights that follow the hand, the level's sun and sky light, and a
// post-process (vignette, bloom, grading, depth of field), blended when switching.
//
// Place one in the lighting sublevel (Scripts/add_lighting_rig.py). In Play, PresetKey (default L) cycles the presets.
// Default presets: 0 Day (the level as it was), 1 Concert (dark hall, warm spot from above, rim from behind),
// 2 Film (soft three-point light), 3 Warm Side (one low warm side light, like a concert photo). Edit the Presets array on the actor to tune them (Play to see sun / sky changes).
//
// The hand and keyboard are found at runtime (the first APianoKeyboardActor and its HandActor), because the rig lives
// in a sublevel and actors cannot reference actors of another level. Light offsets are in the keyboard frame
// (X depth into the piano, Y toward higher keys, Z up), relative to TargetBone on the hand.

#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "InputCoreTypes.h"
#include "PianoLightingRig.generated.h"

class USpotLightComponent;
class URectLightComponent;
class UPostProcessComponent;
class ADirectionalLight;
class ASkyLight;

/** One rig light. Intensity in candelas; 0 = off. */
USTRUCT(BlueprintType)
struct FPianoRigLight
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Light", meta = (ClampMin = "0.0"))
	float IntensityCd = 0.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Light", meta = (ClampMin = "1700.0", ClampMax = "12000.0"))
	float TemperatureK = 5500.0f;

	/** Position relative to the target, keyboard frame (cm): X depth (+ into the piano, - = player side), Y lateral (+ = higher keys), Z up. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Light")
	FVector OffsetCm = FVector(-60.0, 0.0, 80.0);

	/** Light size (cm): spot source radius / rect panel width. Bigger = softer shadows. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Light", meta = (ClampMin = "0.0", ClampMax = "200.0"))
	float SoftnessCm = 5.0f;

	/** Spot outer cone (deg). Ignored by the rect (fill) light. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Light", meta = (ClampMin = "1.0", ClampMax = "80.0"))
	float ConeDeg = 30.0f;
};

USTRUCT(BlueprintType)
struct FPianoLightPreset
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Preset")
	FString Name = TEXT("Preset");

	/** Multiplier on the level's DirectionalLight / SkyLight intensity as it was at BeginPlay. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Preset|Level", meta = (ClampMin = "0.0", ClampMax = "4.0"))
	float SunScale = 1.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Preset|Level", meta = (ClampMin = "0.0", ClampMax = "4.0"))
	float SkyScale = 1.0f;

	/** Main light (spot). */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Preset|Lights")
	FPianoRigLight Key;

	/** Soft fill (rect panel). */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Preset|Lights")
	FPianoRigLight Fill;

	/** Back light (spot) that outlines the hand and shows the skin's subsurface glow. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Preset|Lights")
	FPianoRigLight Rim;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Preset|Post", meta = (ClampMin = "0.0", ClampMax = "1.0"))
	float Vignette = 0.4f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Preset|Post", meta = (ClampMin = "0.0", ClampMax = "8.0"))
	float Bloom = 0.675f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Preset|Post", meta = (ClampMin = "0.5", ClampMax = "1.5"))
	float Contrast = 1.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Preset|Post", meta = (ClampMin = "0.0", ClampMax = "2.0"))
	float Saturation = 1.0f;

	/** White balance (K). Below 6500 = image looks cooler, above = warmer. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Preset|Post", meta = (ClampMin = "1500.0", ClampMax = "15000.0"))
	float WhiteTemp = 6500.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Preset|Post", meta = (ClampMin = "0.0", ClampMax = "1.0"))
	float FilmGrain = 0.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Preset|Post", meta = (ClampMin = "-8.0", ClampMax = "8.0"))
	float ExposureBias = 0.0f;

	/** Depth of field f-stop, focused on the hand. 0 = off (sharp). */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Preset|Post", meta = (ClampMin = "0.0", ClampMax = "32.0"))
	float DofFstop = 0.0f;
};

UCLASS()
class PIANOHAND_SIMULATOR_API APianoLightingRig : public AActor
{
	GENERATED_BODY()

public:
	APianoLightingRig();

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoLighting")
	TArray<FPianoLightPreset> Presets;

	/** Preset at Play start. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoLighting", meta = (ClampMin = "0"))
	int32 StartPreset = 1;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoLighting")
	FKey PresetKey = EKeys::L;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoLighting", meta = (ClampMin = "0.0", ClampMax = "5.0"))
	float BlendSeconds = 1.0f;

	/** Bone the lights aim at (the rig follows it). */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoLighting")
	FName TargetBone = TEXT("middle_01_r");

	/** The level's sun and sky light (same sublevel as the rig). Empty = not touched. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoLighting")
	TObjectPtr<ADirectionalLight> Sun;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoLighting")
	TObjectPtr<ASkyLight> Sky;

	/** Show the preset name on screen when it changes. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoLighting")
	bool bShowStatus = true;

	UFUNCTION(BlueprintCallable, Category = "PianoLighting")
	void SetPreset(int32 Index);

	UFUNCTION(BlueprintCallable, Category = "PianoLighting")
	void NextPreset();

	UFUNCTION(BlueprintPure, Category = "PianoLighting")
	int32 GetPreset() const { return Current; }

	/** Fill Presets with the three defaults (Day / Concert / Film). Editor button. */
	UFUNCTION(CallInEditor, Category = "PianoLighting")
	void ResetPresetsToDefaults();

	virtual void Tick(float DeltaSeconds) override;

protected:
	virtual void BeginPlay() override;

private:
	UPROPERTY(VisibleAnywhere, Category = "PianoLighting")
	TObjectPtr<USceneComponent> Root;

	UPROPERTY(VisibleAnywhere, Category = "PianoLighting")
	TObjectPtr<USpotLightComponent> KeyLight;

	UPROPERTY(VisibleAnywhere, Category = "PianoLighting")
	TObjectPtr<URectLightComponent> FillLight;

	UPROPERTY(VisibleAnywhere, Category = "PianoLighting")
	TObjectPtr<USpotLightComponent> RimLight;

	UPROPERTY(VisibleAnywhere, Category = "PianoLighting")
	TObjectPtr<UPostProcessComponent> Post;

	static FPianoLightPreset Lerp(const FPianoLightPreset& A, const FPianoLightPreset& B, float T);
	void Apply(const FPianoLightPreset& P);
	bool FindTarget(FVector& OutTarget, FVector& OutDepth, FVector& OutLateral, FVector& OutUp) const;

	TWeakObjectPtr<AActor> HandActor;
	TWeakObjectPtr<AActor> PianoActor;
	float SunBase = 0.0f;
	float SkyBase = 0.0f;
	int32 Current = 0;
	FPianoLightPreset From;
	FPianoLightPreset Shown;
	float BlendT = 1.0f;
};

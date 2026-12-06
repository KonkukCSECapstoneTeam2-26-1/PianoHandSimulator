// Play-time lighting presets: key / fill / rim lights, the level's sun and sky light, and a post-process (vignette,
// bloom, grading, depth of field), blended when switching.
//
// bLightWholeKeyboard (default): the lights stay fixed over the keyboard like a stage spot - aimed at the keyboard's
// centre, the preset offsets scaled up (KeyboardDistanceScale) and the spot cones opened just enough to cover every key
// (+ KeyboardPaddingCm), with a soft edge (KeyboardConeMarginDeg). Off: the lights follow TargetBone on the right hand.
//
// Place one in the lighting sublevel (Scripts/add_lighting_rig.py). In Play, PresetKey (default L) cycles the presets.
// Default presets: 0 Day (the level as it was), 1 Room (soft ceiling light, the start preset), 2 Concert (dark hall, warm
// spot from above, rim from behind), 3 Film (soft three-point light), 4 Warm Side (one low warm side light, like a concert
// photo). Edit the Presets array on the actor to tune them (Play to see sun / sky changes).
//
// The hands and keyboard are found at runtime (the first APianoKeyboardActor, its HandActor and LeftHandActor), because
// the rig lives in a sublevel and actors cannot reference actors of another level. Light offsets are in the keyboard
// actor's frame (X depth into the piano, Y = actor +Y, Z up), relative to the keyboard centre or to TargetBone.
// Depth of field focuses on the middle of the two hands (one hand: that hand).

#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "InputCoreTypes.h"
#include "PianoLightingRig.generated.h"

class USpotLightComponent;
class ULocalLightComponent;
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

	/** Light the whole keyboard from fixed positions (a spot on the keys) instead of following the right hand. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoLighting|Keyboard")
	bool bLightWholeKeyboard = true;

	/** Keyboard mode: the presets' light offsets are multiplied by this (farther lights = more even over the keys).
	 *  Intensity is multiplied by its square, so the keyboard centre stays as bright as the preset says. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoLighting|Keyboard", meta = (ClampMin = "1.0", ClampMax = "4.0"))
	float KeyboardDistanceScale = 1.6f;

	/** Keyboard mode: the presets' lateral (Y) offset is multiplied by this. 1 = the preset's side angle (one end of the
	 *  keyboard brighter), 0 = straight in front / behind (even along the keys). */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoLighting|Keyboard", meta = (ClampMin = "0.0", ClampMax = "1.0"))
	float KeyboardLateralScale = 0.4f;

	/** Keyboard mode: area around the keys that is still fully lit (cm). */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoLighting|Keyboard", meta = (ClampMin = "0.0", ClampMax = "50.0"))
	float KeyboardPaddingCm = 6.0f;

	/** Keyboard mode: soft edge of the pool of light outside the fully lit area (deg). */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoLighting|Keyboard", meta = (ClampMin = "0.0", ClampMax = "30.0"))
	float KeyboardConeMarginDeg = 4.0f;

	/** Bone the lights aim at when bLightWholeKeyboard is off (the rig follows it), and the depth of field focus. */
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

	/** Fill Presets with the defaults (Day / Room / Concert / Film / Warm Side). Editor button. */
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
	/** Keyboard mode placement: returns the cone (deg) that covers the keys + padding; scales the intensity in OutLight. */
	float PlaceOverKeyboard(ULocalLightComponent* C, FPianoRigLight& InOutLight, const FVector& Center, const FVector& Half,
		const FVector& D, const FVector& Lat, const FVector& Up) const;

	TWeakObjectPtr<AActor> HandActor;
	TWeakObjectPtr<AActor> LeftHandActor;
	TWeakObjectPtr<AActor> PianoActor;
	float SunBase = 0.0f;
	float SkyBase = 0.0f;
	int32 Current = 0;
	FPianoLightPreset From;
	FPianoLightPreset Shown;
	float BlendT = 1.0f;
};

#include "PianoLightingRig.h"

#include "../Piano/PianoKeyboardActor.h"
#include "Camera/PlayerCameraManager.h"
#include "Components/DirectionalLightComponent.h"
#include "Components/PostProcessComponent.h"
#include "Components/RectLightComponent.h"
#include "Components/SkeletalMeshComponent.h"
#include "Components/SkyLightComponent.h"
#include "Components/SpotLightComponent.h"
#include "Engine/DirectionalLight.h"
#include "Engine/Engine.h"
#include "Engine/SkyLight.h"
#include "EngineUtils.h"
#include "GameFramework/PlayerController.h"

DEFINE_LOG_CATEGORY_STATIC(LogPianoLighting, Log, All);

namespace
{
	FPianoRigLight MakeLight(float Cd, float K, const FVector& Offset, float Soft, float Cone)
	{
		FPianoRigLight L;
		L.IntensityCd = Cd;
		L.TemperatureK = K;
		L.OffsetCm = Offset;
		L.SoftnessCm = Soft;
		L.ConeDeg = Cone;
		return L;
	}

	FPianoRigLight LerpLight(const FPianoRigLight& A, const FPianoRigLight& B, float T)
	{
		FPianoRigLight L;
		L.IntensityCd = FMath::Lerp(A.IntensityCd, B.IntensityCd, T);
		L.TemperatureK = FMath::Lerp(A.TemperatureK, B.TemperatureK, T);
		// a light that is off in one preset takes the other preset's placement, so it fades in place instead of flying
		const FPianoRigLight& PA = A.IntensityCd > 0.0f ? A : B;
		const FPianoRigLight& PB = B.IntensityCd > 0.0f ? B : A;
		L.OffsetCm = FMath::Lerp(PA.OffsetCm, PB.OffsetCm, T);
		L.SoftnessCm = FMath::Lerp(PA.SoftnessCm, PB.SoftnessCm, T);
		L.ConeDeg = FMath::Lerp(PA.ConeDeg, PB.ConeDeg, T);
		return L;
	}

	void PlaceLight(ULocalLightComponent* C, const FPianoRigLight& L, const FVector& Target, const FVector& D, const FVector& Lat, const FVector& Up)
	{
		const FVector Pos = Target + D * L.OffsetCm.X + Lat * L.OffsetCm.Y + Up * L.OffsetCm.Z;
		C->SetWorldLocationAndRotation(Pos, (Target - Pos).Rotation());
	}

	void SetLight(ULocalLightComponent* C, const FPianoRigLight& L)
	{
		C->SetIntensity(L.IntensityCd);
		C->SetTemperature(L.TemperatureK);
		C->SetVisibility(L.IntensityCd > 0.001f);
	}
}

APianoLightingRig::APianoLightingRig()
{
	PrimaryActorTick.bCanEverTick = true;

	Root = CreateDefaultSubobject<USceneComponent>(TEXT("Root"));
	RootComponent = Root;

	KeyLight = CreateDefaultSubobject<USpotLightComponent>(TEXT("KeyLight"));
	FillLight = CreateDefaultSubobject<URectLightComponent>(TEXT("FillLight"));
	RimLight = CreateDefaultSubobject<USpotLightComponent>(TEXT("RimLight"));
	for (ULocalLightComponent* C : { (ULocalLightComponent*)KeyLight, (ULocalLightComponent*)FillLight, (ULocalLightComponent*)RimLight })
	{
		C->SetupAttachment(Root);
		C->SetMobility(EComponentMobility::Movable);
		C->IntensityUnits = ELightUnits::Candelas;
		C->Intensity = 0.0f;          // dark until Play: the editor view is not changed
		C->bUseTemperature = true;
		C->SetVisibleFlag(false);
	}
	KeyLight->ContactShadowLength = 0.05f;   // short screen-space shadows: fingers on the keys
	RimLight->ContactShadowLength = 0.02f;
	FillLight->CastShadows = false;          // a fill should not add a second shadow

	Post = CreateDefaultSubobject<UPostProcessComponent>(TEXT("Post"));
	Post->SetupAttachment(Root);
	Post->bUnbound = true;
	Post->Priority = 10.0f;                  // above the level's exposure volume
	Post->BlendWeight = 0.0f;                // off in the editor, on at Play

	ResetPresetsToDefaults();
}

void APianoLightingRig::ResetPresetsToDefaults()
{
	Presets.Reset();

	FPianoLightPreset Day;                   // the level as it was: sun + sky, no rig lights, neutral post
	Day.Name = TEXT("Day (original)");
	Presets.Add(Day);

	FPianoLightPreset Concert;               // dark hall, warm spot from above the player, cool rim from behind
	Concert.Name = TEXT("Concert");
	Concert.SunScale = 0.0f;
	Concert.SkyScale = 0.03f;
	Concert.Key = MakeLight(14.0f, 3200.0f, FVector(-45.0, -15.0, 95.0), 6.0f, 22.0f);
	Concert.Fill = MakeLight(0.8f, 4200.0f, FVector(-60.0, 50.0, 15.0), 60.0f, 30.0f);
	Concert.Rim = MakeLight(22.0f, 5200.0f, FVector(60.0, 20.0, 55.0), 3.0f, 25.0f);
	Concert.Vignette = 0.65f;
	Concert.Bloom = 0.9f;
	Concert.Contrast = 1.12f;
	Concert.Saturation = 0.92f;
	Concert.WhiteTemp = 5800.0f;
	Concert.FilmGrain = 0.15f;
	Concert.DofFstop = 2.8f;
	Presets.Add(Concert);

	FPianoLightPreset Film;                  // soft three-point light, dark background
	Film.Name = TEXT("Film (three-point)");
	Film.SunScale = 0.0f;
	Film.SkyScale = 0.08f;
	Film.Key = MakeLight(10.0f, 5200.0f, FVector(-50.0, -55.0, 60.0), 18.0f, 35.0f);
	Film.Fill = MakeLight(3.0f, 6500.0f, FVector(-45.0, 65.0, 25.0), 60.0f, 30.0f);
	Film.Rim = MakeLight(12.0f, 5600.0f, FVector(60.0, 10.0, 50.0), 4.0f, 30.0f);
	Film.Vignette = 0.35f;
	Film.Bloom = 0.7f;
	Film.Contrast = 1.05f;
	Film.WhiteTemp = 6300.0f;
	Film.FilmGrain = 0.05f;
	Film.DofFstop = 4.0f;
	Presets.Add(Film);

	// One warm, low side light from the player's low-key side: it grazes the back of the hand (no blown-out top) and
	// lights the finger sides, wrist and white keys; the far side falls into shadow. Almost no rim, black background.
	FPianoLightPreset WarmSide;
	WarmSide.Name = TEXT("Warm Side");
	WarmSide.SunScale = 0.0f;
	WarmSide.SkyScale = 0.02f;
	WarmSide.Key = MakeLight(8.0f, 2900.0f, FVector(-55.0, -60.0, 35.0), 15.0f, 30.0f);
	WarmSide.Fill = MakeLight(0.4f, 3500.0f, FVector(-50.0, 55.0, 15.0), 60.0f, 30.0f);
	WarmSide.Rim = MakeLight(3.0f, 4500.0f, FVector(60.0, 15.0, 20.0), 5.0f, 30.0f);
	WarmSide.Vignette = 0.6f;
	WarmSide.Bloom = 0.5f;
	WarmSide.Contrast = 1.05f;
	WarmSide.Saturation = 1.0f;
	WarmSide.WhiteTemp = 6500.0f;            // neutral: keep the light's own warmth
	WarmSide.FilmGrain = 0.08f;
	WarmSide.DofFstop = 2.8f;
	Presets.Add(WarmSide);
}

void APianoLightingRig::BeginPlay()
{
	Super::BeginPlay();

	SunBase = Sun ? Sun->GetLightComponent()->Intensity : 0.0f;
	SkyBase = (Sky && Sky->GetLightComponent()) ? Sky->GetLightComponent()->Intensity : 0.0f;

	for (TActorIterator<APianoKeyboardActor> It(GetWorld()); It; ++It)
	{
		PianoActor = *It;
		HandActor = It->HandActor.Get();
		break;
	}
	UE_LOG(LogPianoLighting, Log, TEXT("[PianoLighting] ready: %d presets, %s toggles | hand %s, piano %s, sun %s (%.2f), sky %s (%.2f)"),
		Presets.Num(), *PresetKey.ToString(), *GetNameSafe(HandActor.Get()), *GetNameSafe(PianoActor.Get()),
		*GetNameSafe(Sun.Get()), SunBase, *GetNameSafe(Sky.Get()), SkyBase);

	if (Presets.Num() == 0)
	{
		return;
	}
	Post->BlendWeight = 1.0f;
	Current = FMath::Clamp(StartPreset, 0, Presets.Num() - 1);
	Shown = Presets[Current];
	From = Shown;
	BlendT = 1.0f;
	Apply(Shown);
}

void APianoLightingRig::SetPreset(int32 Index)
{
	if (Presets.Num() == 0)
	{
		return;
	}
	Current = ((Index % Presets.Num()) + Presets.Num()) % Presets.Num();
	From = Shown;
	BlendT = BlendSeconds > 0.0f ? 0.0f : 1.0f;
	UE_LOG(LogPianoLighting, Log, TEXT("[PianoLighting] preset %d: %s"), Current, *Presets[Current].Name);
	if (bShowStatus && GEngine)
	{
		GEngine->AddOnScreenDebugMessage(-1, 2.0f, FColor::White, FString::Printf(TEXT("Lighting: %s (%s)"), *Presets[Current].Name, *PresetKey.ToString()));
	}
}

void APianoLightingRig::NextPreset()
{
	SetPreset(Current + 1);
}

void APianoLightingRig::Tick(float DeltaSeconds)
{
	Super::Tick(DeltaSeconds);
	if (Presets.Num() == 0)
	{
		return;
	}

	if (APlayerController* PC = GetWorld() ? GetWorld()->GetFirstPlayerController() : nullptr)
	{
		if (PresetKey.IsValid() && PC->WasInputKeyJustPressed(PresetKey))
		{
			NextPreset();
		}
	}

	const FPianoLightPreset& Target = Presets[FMath::Clamp(Current, 0, Presets.Num() - 1)];
	if (BlendT < 1.0f)
	{
		BlendT = FMath::Min(1.0f, BlendT + DeltaSeconds / FMath::Max(BlendSeconds, 0.001f));
		Shown = Lerp(From, Target, FMath::SmoothStep(0.0f, 1.0f, BlendT));
	}
	else
	{
		Shown = Target;   // also picks up edits made in the Details panel during Play
	}
	Apply(Shown);
}

FPianoLightPreset APianoLightingRig::Lerp(const FPianoLightPreset& A, const FPianoLightPreset& B, float T)
{
	FPianoLightPreset P = T < 0.5f ? A : B;
	P.SunScale = FMath::Lerp(A.SunScale, B.SunScale, T);
	P.SkyScale = FMath::Lerp(A.SkyScale, B.SkyScale, T);
	P.Key = LerpLight(A.Key, B.Key, T);
	P.Fill = LerpLight(A.Fill, B.Fill, T);
	P.Rim = LerpLight(A.Rim, B.Rim, T);
	P.Vignette = FMath::Lerp(A.Vignette, B.Vignette, T);
	P.Bloom = FMath::Lerp(A.Bloom, B.Bloom, T);
	P.Contrast = FMath::Lerp(A.Contrast, B.Contrast, T);
	P.Saturation = FMath::Lerp(A.Saturation, B.Saturation, T);
	P.WhiteTemp = FMath::Lerp(A.WhiteTemp, B.WhiteTemp, T);
	P.FilmGrain = FMath::Lerp(A.FilmGrain, B.FilmGrain, T);
	P.ExposureBias = FMath::Lerp(A.ExposureBias, B.ExposureBias, T);
	// DOF off (0) blends as f/32 (practically sharp), so it fades instead of popping
	const float FA = A.DofFstop > 0.0f ? A.DofFstop : 32.0f;
	const float FB = B.DofFstop > 0.0f ? B.DofFstop : 32.0f;
	const float F = FMath::Lerp(FA, FB, T);
	P.DofFstop = F >= 31.9f ? 0.0f : F;
	return P;
}

bool APianoLightingRig::FindTarget(FVector& OutTarget, FVector& OutDepth, FVector& OutLateral, FVector& OutUp) const
{
	const AActor* Hand = HandActor.Get();
	if (Hand == nullptr)
	{
		return false;
	}
	OutTarget = Hand->GetActorLocation();
	if (const USkeletalMeshComponent* Skel = Hand->FindComponentByClass<USkeletalMeshComponent>())
	{
		OutTarget = Skel->GetBoneIndex(TargetBone) != INDEX_NONE ? Skel->GetSocketLocation(TargetBone) : Skel->Bounds.Origin;
	}
	const AActor* Frame = PianoActor.IsValid() ? PianoActor.Get() : Hand;
	OutDepth = Frame->GetActorForwardVector();
	OutLateral = Frame->GetActorRightVector();
	OutUp = Frame->GetActorUpVector();
	return true;
}

void APianoLightingRig::Apply(const FPianoLightPreset& P)
{
	if (Sun && Sun->GetLightComponent())
	{
		Sun->GetLightComponent()->SetIntensity(SunBase * P.SunScale);
	}
	if (Sky && Sky->GetLightComponent())
	{
		Sky->GetLightComponent()->SetIntensity(SkyBase * P.SkyScale);
	}

	FVector T, D, Lat, Up;
	const bool bHasTarget = FindTarget(T, D, Lat, Up);
	if (bHasTarget)
	{
		PlaceLight(KeyLight, P.Key, T, D, Lat, Up);
		PlaceLight(FillLight, P.Fill, T, D, Lat, Up);
		PlaceLight(RimLight, P.Rim, T, D, Lat, Up);
	}
	SetLight(KeyLight, bHasTarget ? P.Key : FPianoRigLight());
	SetLight(FillLight, bHasTarget ? P.Fill : FPianoRigLight());
	SetLight(RimLight, bHasTarget ? P.Rim : FPianoRigLight());
	KeyLight->SetOuterConeAngle(P.Key.ConeDeg);
	KeyLight->SetInnerConeAngle(P.Key.ConeDeg * 0.5f);
	KeyLight->SetSourceRadius(P.Key.SoftnessCm);
	RimLight->SetOuterConeAngle(P.Rim.ConeDeg);
	RimLight->SetInnerConeAngle(P.Rim.ConeDeg * 0.5f);
	RimLight->SetSourceRadius(P.Rim.SoftnessCm);
	FillLight->SetSourceWidth(P.Fill.SoftnessCm);
	FillLight->SetSourceHeight(P.Fill.SoftnessCm * 0.6f);

	FPostProcessSettings& S = Post->Settings;
	S.bOverride_VignetteIntensity = true;   S.VignetteIntensity = P.Vignette;
	S.bOverride_BloomIntensity = true;      S.BloomIntensity = P.Bloom;
	S.bOverride_ColorContrast = true;       S.ColorContrast = FVector4(P.Contrast, P.Contrast, P.Contrast, 1.0);
	S.bOverride_ColorSaturation = true;     S.ColorSaturation = FVector4(P.Saturation, P.Saturation, P.Saturation, 1.0);
	S.bOverride_WhiteTemp = true;           S.WhiteTemp = P.WhiteTemp;
	S.bOverride_FilmGrainIntensity = true;  S.FilmGrainIntensity = P.FilmGrain;
	S.bOverride_AutoExposureBias = true;    S.AutoExposureBias = P.ExposureBias;
	S.bOverride_DepthOfFieldFstop = P.DofFstop > 0.0f;
	S.bOverride_DepthOfFieldFocalDistance = P.DofFstop > 0.0f;
	if (P.DofFstop > 0.0f && bHasTarget)
	{
		S.DepthOfFieldFstop = P.DofFstop;
		const APlayerController* PC = GetWorld() ? GetWorld()->GetFirstPlayerController() : nullptr;
		if (PC && PC->PlayerCameraManager)
		{
			S.DepthOfFieldFocalDistance = FVector::Dist(PC->PlayerCameraManager->GetCameraLocation(), T);   // focus on the hand
		}
	}
}

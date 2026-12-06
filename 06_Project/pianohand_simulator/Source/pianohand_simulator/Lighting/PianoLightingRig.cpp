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

	// 12-06 (user reference: a home-studio piano video): a room lit from the ceiling - one broad soft source above and in
	// front of the player, the room's ambient light filling the shadows, low contrast. The back of the hand gets a wide,
	// gentle highlight instead of a hot spot, so its relief and sheen stay readable. Start preset.
	FPianoLightPreset Room;
	Room.Name = TEXT("Room (soft ceiling)");
	Room.SunScale = 0.0f;
	Room.SkyScale = 0.6f;
	Room.Key = MakeLight(4.0f, 5000.0f, FVector(-55.0, -10.0, 110.0), 60.0f, 30.0f);
	Room.Fill = MakeLight(2.0f, 5800.0f, FVector(-60.0, 30.0, 55.0), 150.0f, 30.0f);
	Room.Rim = MakeLight(3.0f, 5200.0f, FVector(60.0, 10.0, 60.0), 10.0f, 30.0f);
	Room.Vignette = 0.25f;
	Room.Bloom = 0.4f;
	Room.Contrast = 0.98f;
	Room.Saturation = 0.95f;
	Room.WhiteTemp = 6200.0f;
	Room.FilmGrain = 0.0f;
	Room.DofFstop = 5.6f;
	Presets.Add(Room);

	FPianoLightPreset Concert;               // dark hall, warm spot from above the player, cool rim from behind
	Concert.Name = TEXT("Concert");
	Concert.SunScale = 0.0f;
	Concert.SkyScale = 0.03f;
	// 12-06: key 14 -> 7 cd, source 6 -> 20 cm, moved toward the player and lower: from straight above, a small hard
	// spot blew the back of the hand out to white
	Concert.Key = MakeLight(7.0f, 3200.0f, FVector(-65.0, -15.0, 80.0), 20.0f, 22.0f);
	Concert.Fill = MakeLight(1.2f, 4200.0f, FVector(-60.0, 50.0, 15.0), 60.0f, 30.0f);
	Concert.Rim = MakeLight(12.0f, 5200.0f, FVector(60.0, 20.0, 55.0), 3.0f, 25.0f);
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
	Film.Key = MakeLight(6.0f, 5200.0f, FVector(-50.0, -55.0, 60.0), 30.0f, 35.0f);   // 12-06: 10 -> 6 cd, softer
	Film.Fill = MakeLight(3.0f, 6500.0f, FVector(-45.0, 65.0, 25.0), 60.0f, 30.0f);
	Film.Rim = MakeLight(7.0f, 5600.0f, FVector(60.0, 10.0, 50.0), 4.0f, 30.0f);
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
		LeftHandActor = It->LeftHandActor.Get();
		break;
	}
	UE_LOG(LogPianoLighting, Log, TEXT("[PianoLighting] ready: %d presets, %s toggles | %s | hands %s + %s, piano %s, sun %s (%.2f), sky %s (%.2f)"),
		Presets.Num(), *PresetKey.ToString(),
		bLightWholeKeyboard ? *FString::Printf(TEXT("fixed over the keyboard (distance x%.2f, lateral x%.2f)"), KeyboardDistanceScale, KeyboardLateralScale)
		                    : TEXT("following the right hand"),
		*GetNameSafe(HandActor.Get()), *GetNameSafe(LeftHandActor.Get()), *GetNameSafe(PianoActor.Get()),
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

namespace
{
	FVector HandPoint(const AActor* Hand, FName Bone)
	{
		if (const USkeletalMeshComponent* Skel = Hand->FindComponentByClass<USkeletalMeshComponent>())
		{
			return Skel->GetBoneIndex(Bone) != INDEX_NONE ? Skel->GetSocketLocation(Bone) : Skel->Bounds.Origin;
		}
		return Hand->GetActorLocation();
	}
}

bool APianoLightingRig::FindTarget(FVector& OutTarget, FVector& OutDepth, FVector& OutLateral, FVector& OutUp) const
{
	const AActor* Hand = HandActor.Get();
	if (Hand == nullptr)
	{
		return false;
	}
	OutTarget = HandPoint(Hand, TargetBone);
	const AActor* Frame = PianoActor.IsValid() ? PianoActor.Get() : Hand;
	OutDepth = Frame->GetActorForwardVector();
	OutLateral = Frame->GetActorRightVector();
	OutUp = Frame->GetActorUpVector();
	return true;
}

float APianoLightingRig::PlaceOverKeyboard(ULocalLightComponent* C, FPianoRigLight& InOutLight, const FVector& Center,
	const FVector& Half, const FVector& D, const FVector& Lat, const FVector& Up) const
{
	const float K = KeyboardDistanceScale;
	const FVector Off = InOutLight.OffsetCm * FVector(K, K * KeyboardLateralScale, K);   // keyboard frame
	const FVector Pos = Center + D * Off.X + Lat * Off.Y + Up * Off.Z;
	const FVector Dir = (Center - Pos).GetSafeNormal();
	C->SetWorldLocationAndRotation(Pos, Dir.Rotation());
	// the same light level at the keyboard centre as the preset gives at its (unscaled) distance
	InOutLight.IntensityCd *= float((Center - Pos).SizeSquared() / FMath::Max(InOutLight.OffsetCm.SizeSquared(), 1.0));

	// widest angle from the light's axis to a corner of the key area (+ padding)
	double MaxCos = 1.0;
	for (int32 Sx = -1; Sx <= 1; Sx += 2)
	{
		for (int32 Sy = -1; Sy <= 1; Sy += 2)
		{
			const FVector Corner = Center + D * (Sx * (Half.X + KeyboardPaddingCm)) + Lat * (Sy * (Half.Y + KeyboardPaddingCm));
			MaxCos = FMath::Min(MaxCos, FVector::DotProduct(Dir, (Corner - Pos).GetSafeNormal()));
		}
	}
	return float(FMath::RadiansToDegrees(FMath::Acos(FMath::Clamp(MaxCos, -1.0, 1.0))));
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
	if (bHasTarget && LeftHandActor.IsValid())
	{
		T = (T + HandPoint(LeftHandActor.Get(), TargetBone)) * 0.5;   // focus between the hands
	}

	FVector KeyCenter, KeyHalf;
	const APianoKeyboardActor* Keyboard = Cast<APianoKeyboardActor>(PianoActor.Get());
	const bool bOverKeys = bLightWholeKeyboard && Keyboard && Keyboard->GetKeyArea(KeyCenter, KeyHalf);
	FPianoRigLight Key = P.Key, Fill = P.Fill, Rim = P.Rim;
	if (bOverKeys)
	{
		D = Keyboard->GetActorForwardVector();
		Lat = Keyboard->GetActorRightVector();
		Up = Keyboard->GetActorUpVector();
		const float KeyCone = PlaceOverKeyboard(KeyLight, Key, KeyCenter, KeyHalf, D, Lat, Up);
		PlaceOverKeyboard(FillLight, Fill, KeyCenter, KeyHalf, D, Lat, Up);
		const float RimCone = PlaceOverKeyboard(RimLight, Rim, KeyCenter, KeyHalf, D, Lat, Up);
		// fully lit over the keys, a soft edge just outside: a pool of light on the keyboard
		KeyLight->SetInnerConeAngle(FMath::Min(KeyCone, 79.0f));
		KeyLight->SetOuterConeAngle(FMath::Min(KeyCone + KeyboardConeMarginDeg, 80.0f));
		RimLight->SetInnerConeAngle(FMath::Min(RimCone, 79.0f));
		RimLight->SetOuterConeAngle(FMath::Min(RimCone + KeyboardConeMarginDeg, 80.0f));
	}
	else if (bHasTarget)
	{
		PlaceLight(KeyLight, Key, T, D, Lat, Up);
		PlaceLight(FillLight, Fill, T, D, Lat, Up);
		PlaceLight(RimLight, Rim, T, D, Lat, Up);
		KeyLight->SetOuterConeAngle(Key.ConeDeg);
		KeyLight->SetInnerConeAngle(Key.ConeDeg * 0.5f);
		RimLight->SetOuterConeAngle(Rim.ConeDeg);
		RimLight->SetInnerConeAngle(Rim.ConeDeg * 0.5f);
	}
	const bool bPlaced = bOverKeys || bHasTarget;
	SetLight(KeyLight, bPlaced ? Key : FPianoRigLight());
	SetLight(FillLight, bPlaced ? Fill : FPianoRigLight());
	SetLight(RimLight, bPlaced ? Rim : FPianoRigLight());
	KeyLight->SetSourceRadius(P.Key.SoftnessCm);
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
			S.DepthOfFieldFocalDistance = FVector::Dist(PC->PlayerCameraManager->GetCameraLocation(), T);   // focus between the hands
		}
	}
}

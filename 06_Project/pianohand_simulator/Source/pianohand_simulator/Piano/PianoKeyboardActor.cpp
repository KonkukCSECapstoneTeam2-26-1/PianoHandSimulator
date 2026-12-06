#include "PianoKeyboardActor.h"
#include "../pianohand_simulator.h"
#include "../Motion/PianoHandWristMotionComponent.h"

#include "Components/SceneComponent.h"
#include "Components/SkeletalMeshComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Engine/Engine.h"
#include "Engine/StaticMesh.h"
#include "Engine/World.h"
#include "GameFramework/PlayerController.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "Materials/MaterialInterface.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "UObject/ConstructorHelpers.h"

DEFINE_LOG_CATEGORY_STATIC(LogPianoKeyboard, Log, All);

namespace PianoKeys
{
	// IK program constants (02_IK/src/Vulkan_IK_Tutorial.cpp) in IK units
	constexpr float IkWhitePressY = -0.5f;              // getKeyPosition() white pressY
	constexpr float IkBlackPressY = -0.35f;             // getKeyPosition() black pressY
	constexpr float BlackWidthRatio = 0.5f;             // blackKeyWidthRatio
	// IK unit -> cm, fixed like the IK's kIkUnitPerCm = 0.45 / 2.3 (1 unit = 5.1111 cm). Since IK df14f42 the key
	// width (kWhiteKeyWidthCm) and this scale are separate, so WhiteKeyWidthCm must not change it (01_Design/19 §2).
	constexpr float CmPerIkUnit = 2.3f / 0.45f;

	/** The two layout settings of the actor, and what follows from them. */
	struct FLayout
	{
		float WhiteWidth = 2.3f;                         // cm, key spacing only
		float BiasScale = 1.0f;
		float CmPerIk() const { return CmPerIkUnit; }
		float WhiteTop() const { return IkWhitePressY * CmPerIk(); }
		float BlackTop() const { return IkBlackPressY * CmPerIk(); }
	};

	// real key proportions (cm)
	constexpr float WhiteGap = 0.15f;
	constexpr float WhiteLength = 15.0f;
	constexpr float WhiteThickness = 2.2f;
	constexpr float BlackLength = 9.5f;
	constexpr float BlackFront = 5.5f;                  // black key front edge, behind the white front edge (depth 0)
	constexpr float HingeBehindFront = 40.0f;           // key lever pivot, well inside the action

	constexpr int32 LowestPitch = 21;                   // A0
	constexpr int32 HighestPitch = 108;                 // C8

	bool IsBlack(int32 Pitch)
	{
		static const bool Black[12] = { false, true, false, true, false, false, true, false, true, false, true, false };
		return Black[((Pitch % 12) + 12) % 12];
	}

	/** Lateral centre of a key (cm), getKeyLayout() of the IK program. */
	float Lateral(int32 Pitch, const FLayout& L)
	{
		static const float WhiteIndex[12] = { 0, 0, 1, 1, 2, 3, 3, 4, 4, 5, 5, 6 };
		static const float BlackBias[12] = { 0, -0.15f, 0, 0.15f, 0, 0, -0.15f, 0, 0, 0, 0.15f, 0 };
		const int32 Semi = Pitch - 60;
		const int32 Octave = FMath::FloorToInt(Semi / 12.0f);
		const int32 N = Semi - Octave * 12;
		float Z = (Octave * 7.0f + WhiteIndex[N]) * L.WhiteWidth;
		if (IsBlack(Pitch))
		{
			Z += L.WhiteWidth * (0.5f + BlackBias[N] * L.BiasScale);
		}
		return Z;
	}
}

APianoKeyboardActor::APianoKeyboardActor()
{
	PrimaryActorTick.bCanEverTick = true;
	PrimaryActorTick.TickGroup = TG_PostPhysics;   // after the hand animation advanced this frame
	RootComponent = CreateDefaultSubobject<USceneComponent>(TEXT("Root"));
}

UPianoHandWristMotionComponent* APianoKeyboardActor::FindWrist() const
{
	return HandActor ? HandActor->FindComponentByClass<UPianoHandWristMotionComponent>() : nullptr;
}

void APianoKeyboardActor::OnConstruction(const FTransform& Transform)
{
	Super::OnConstruction(Transform);
	Rebuild();
}

void APianoKeyboardActor::BeginPlay()
{
	Super::BeginPlay();
	Rebuild();   // components made in the editor are transient and do not come along into Play
	LoadNotes();
	LastTime = -1.0;
	MaxTimeSeen = 0.0;
	ContactStartTime = PressMode == EPianoKeyPressMode::Contact ? 0.0 : -1.0;
	UE_LOG(LogPianoKeyboard, Log, TEXT("[PianoKeyboard] press mode %s (%s toggles Schedule / Contact)"),
		PressMode == EPianoKeyPressMode::Contact ? TEXT("Contact") : TEXT("Schedule"), *PressModeToggleKey.ToString());
}

void APianoKeyboardActor::Rebuild()
{
	if (bPlaceUnderHand)
	{
		PlaceUnderHand();
	}
	BuildKeys();
}

void APianoKeyboardActor::PlaceUnderHand()
{
	UPianoHandWristMotionComponent* Wrist = FindWrist();
	FVector Origin, Depth, Height, Lateral;
	if (!Wrist || !Wrist->GetIkFrame(Origin, Depth, Height, Lateral))
	{
		UE_LOG(LogPianoKeyboard, Warning, TEXT("[PianoKeyboard] no hand with a wrist motion component - not placed"));
		return;
	}
	const FRotator Rot = FRotationMatrix::MakeFromXZ(Depth, Height).Rotator();
	LateralSign = FVector::DotProduct(Lateral, FRotationMatrix(Rot).GetScaledAxis(EAxis::Y)) >= 0.0 ? 1.0f : -1.0f;
	SetActorLocationAndRotation(Origin, Rot);
}

UStaticMeshComponent* APianoKeyboardActor::AddBox(const FName& Name, const FVector& Center, const FVector& SizeCm, UMaterialInstanceDynamic* Mat)
{
	static UStaticMesh* Cube = LoadObject<UStaticMesh>(nullptr, TEXT("/Engine/BasicShapes/Cube.Cube"));
	UStaticMeshComponent* C = NewObject<UStaticMeshComponent>(this, MakeUniqueObjectName(this, UStaticMeshComponent::StaticClass(), Name), RF_Transient);
	C->SetStaticMesh(Cube);
	C->SetupAttachment(RootComponent);
	C->SetRelativeLocation(Center);
	C->SetRelativeScale3D(SizeCm / 100.0);   // engine cube is 100 cm, pivot at its centre
	C->SetCollisionEnabled(ECollisionEnabled::NoCollision);
	C->SetMobility(EComponentMobility::Movable);
	if (Mat)
	{
		C->SetMaterial(0, Mat);
	}
	C->RegisterComponent();
	Parts.Add(C);
	return C;
}

void APianoKeyboardActor::BuildKeys()
{
	using namespace PianoKeys;

	for (UStaticMeshComponent* C : Parts)
	{
		if (C)
		{
			C->DestroyComponent();
		}
	}
	Parts.Reset();
	KeyInfo.Reset();

	UMaterialInterface* Base = LoadObject<UMaterialInterface>(nullptr, TEXT("/Engine/BasicShapes/BasicShapeMaterial.BasicShapeMaterial"));
	auto MakeMat = [&](const FLinearColor& Color) -> UMaterialInstanceDynamic*
	{
		UMaterialInstanceDynamic* M = Base ? UMaterialInstanceDynamic::Create(Base, this) : nullptr;
		if (M)
		{
			M->SetVectorParameterValue(TEXT("Color"), Color);
		}
		return M;
	};
	WhiteMat = MakeMat(WhiteKeyColor);
	BlackMat = MakeMat(BlackKeyColor);
	BodyMat = MakeMat(BodyColor);

	FLayout Lay;
	Lay.WhiteWidth = WhiteKeyWidthCm;
	Lay.BiasScale = BlackKeyBiasScale;
	const float WhiteWidth = Lay.WhiteWidth, WhiteTop = Lay.WhiteTop(), BlackTop = Lay.BlackTop();
	auto Lat = [&Lay](int32 Pitch) { return Lateral(Pitch, Lay); };

	// actor local: X = depth (from the white key front edge into the piano), Y = LateralSign * IK lateral, Z = height
	const float S = LateralSign;
	KeyInfo.SetNum(HighestPitch - LowestPitch + 1);
	for (int32 P = LowestPitch; P <= HighestPitch; ++P)
	{
		FKeyInfo& K = KeyInfo[P - LowestPitch];
		const float Y = S * Lat(P);
		const float BlackWidth = WhiteWidth * BlackWidthRatio;
		if (!IsBlack(P))
		{
			// a real white key is notched: full width in front of the black keys, narrowed between them behind
			const float W = WhiteWidth - WhiteGap;
			const float Zc = WhiteTop - WhiteThickness * 0.5f;
			const FVector FrontSize(BlackFront, W, WhiteThickness);
			K.Comp = AddBox(*FString::Printf(TEXT("Key_%d"), P), FVector(BlackFront * 0.5f, Y, Zc), FrontSize, WhiteMat);

			float Lo = Lat(P) - W * 0.5f, Hi = Lat(P) + W * 0.5f;   // in IK lateral (pitch grows with it)
			if (P - 1 >= LowestPitch && IsBlack(P - 1))
			{
				Lo = FMath::Max(Lo, Lat(P - 1) + BlackWidth * 0.5f + WhiteGap * 0.5f);
			}
			if (P + 1 <= HighestPitch && IsBlack(P + 1))
			{
				Hi = FMath::Min(Hi, Lat(P + 1) - BlackWidth * 0.5f - WhiteGap * 0.5f);
			}
			const FVector BackSize(WhiteLength - BlackFront, Hi - Lo, WhiteThickness);
			const FVector Offset((BlackFront + WhiteLength) * 0.5f - BlackFront * 0.5f, S * (Lo + Hi) * 0.5f - Y, 0.0f);
			// child of the front box so both halves tilt together; undo the parent's (non-uniform) scale.
			// The child has no rotation of its own, so the pair stays rigid when the key tilts.
			const FVector ParentScale = FrontSize / 100.0;
			UStaticMeshComponent* Back = AddBox(*FString::Printf(TEXT("KeyBack_%d"), P), Offset / ParentScale, BackSize / 100.0, WhiteMat);
			Back->AttachToComponent(K.Comp, FAttachmentTransformRules::KeepRelativeTransform);
			Back->SetRelativeLocation(Offset / ParentScale);
			Back->SetRelativeScale3D((BackSize / 100.0) / ParentScale);
		}
		else
		{
			// sits in the gap between the white keys' narrow back parts, deep enough that it never shows its bottom
			const float Bottom = WhiteTop - WhiteThickness * 0.8f;
			const FVector Center(BlackFront + BlackLength * 0.5f, Y, (BlackTop + Bottom) * 0.5f);
			K.Comp = AddBox(*FString::Printf(TEXT("Key_%d"), P), Center, FVector(BlackLength, BlackWidth, BlackTop - Bottom), BlackMat);
		}
		K.RestLocation = K.Comp->GetRelativeLocation();
		K.PivotDepth = HingeBehindFront;
		K.bBlack = IsBlack(P);
		K.Y = Y;
		K.HalfWidth = K.bBlack ? BlackWidth * 0.5f : (WhiteWidth - WhiteGap) * 0.5f;
		K.FrontDepth = K.bBlack ? BlackFront : 0.0f;
		K.Top = K.bBlack ? BlackTop : WhiteTop;
	}

	// body: key bed under the keys, back rail with the fallboard, two cheek blocks, a thin key slip in front
	const float Left = FMath::Min(S * Lat(LowestPitch), S * Lat(HighestPitch)) - WhiteWidth * 0.5f;
	const float Right = FMath::Max(S * Lat(LowestPitch), S * Lat(HighestPitch)) + WhiteWidth * 0.5f;
	const float Cheek = 4.0f, Span = Right - Left, MidY = (Left + Right) * 0.5f;
	const float KeyBottom = WhiteTop - WhiteThickness;
	const float BedThick = 4.0f, BackDepth = 9.0f, BackHeight = 7.0f;

	AddBox(TEXT("KeyBed"), FVector((WhiteLength + BackDepth) * 0.5f - 1.0f, MidY, KeyBottom - 0.3f - BedThick * 0.5f),
		FVector(WhiteLength + BackDepth + 2.0f, Span + 2.0f * Cheek, BedThick), BodyMat);
	AddBox(TEXT("BackRail"), FVector(WhiteLength + 0.3f + BackDepth * 0.5f, MidY, KeyBottom - 0.3f + BackHeight * 0.5f),
		FVector(BackDepth, Span + 2.0f * Cheek, BackHeight), BodyMat);
	AddBox(TEXT("Fallboard"), FVector(WhiteLength + 0.3f + 0.75f, MidY, KeyBottom - 0.3f + BackHeight + 6.0f),
		FVector(1.5f, Span + 2.0f * Cheek, 12.0f), BodyMat);
	for (int32 Side = 0; Side < 2; ++Side)
	{
		const float Y = Side == 0 ? Left - Cheek * 0.5f - 0.1f : Right + Cheek * 0.5f + 0.1f;
		AddBox(Side == 0 ? TEXT("CheekLow") : TEXT("CheekHigh"), FVector((WhiteLength + BackDepth) * 0.5f - 1.0f, Y, KeyBottom - 0.3f + 3.5f),
			FVector(WhiteLength + BackDepth + 2.0f, Cheek, 7.0f), BodyMat);
	}
	AddBox(TEXT("KeySlip"), FVector(-1.0f, MidY, KeyBottom - 0.3f + 1.0f), FVector(1.6f, Span + 2.0f * Cheek, 2.6f), BodyMat);

	UE_LOG(LogPianoKeyboard, Log, TEXT("[PianoKeyboard] built 88 keys (A0..C8), white %.4f cm, black bias x%.2f, span %.1f cm, lateral sign %+.0f"), WhiteWidth, Lay.BiasScale, Span, S);
}

void APianoKeyboardActor::LoadNotes()
{
	FString Path = FingeringCsv;
	if (FPaths::IsRelative(Path))
	{
		Path = FPaths::ConvertRelativePathToFull(FPaths::Combine(FPaths::ProjectDir(), Path));
	}
	TArray<FString> Lines;
	if (!FFileHelper::LoadFileToStringArray(Lines, *Path) || Lines.Num() < 2)
	{
		UE_LOG(LogPianoKeyboard, Warning, TEXT("[PianoKeyboard] cannot read %s - no key presses"), *Path);
		return;
	}
	TArray<FString> Head;
	Lines[0].TrimStartAndEnd().ParseIntoArray(Head, TEXT(","));
	if (Head.Num() > 0)
	{
		Head[0].RemoveFromStart(TEXT("\xFEFF"));   // UTF-8 BOM
	}
	const int32 CPitch = Head.IndexOfByKey(TEXT("Pitch"));
	const int32 CStart = Head.IndexOfByKey(TEXT("StartMs"));
	int32 CHold = Head.IndexOfByKey(TEXT("KeyHoldMs"));
	if (CHold < 0)
	{
		CHold = Head.IndexOfByKey(TEXT("DurationMs"));
	}
	const int32 CHand = Head.IndexOfByKey(TEXT("Hand"));
	if (CPitch < 0 || CStart < 0 || CHold < 0)
	{
		UE_LOG(LogPianoKeyboard, Warning, TEXT("[PianoKeyboard] %s: missing Pitch / StartMs / KeyHoldMs columns"), *Path);
		return;
	}

	int32 Used = 0;
	for (int32 L = 1; L < Lines.Num(); ++L)
	{
		TArray<FString> C;
		Lines[L].ParseIntoArray(C, TEXT(","), false);
		if (C.Num() <= FMath::Max3(CPitch, CStart, CHold))
		{
			continue;
		}
		const bool bLeft = CHand >= 0 && C.IsValidIndex(CHand) && C[CHand].TrimStartAndEnd() == TEXT("Left");
		if ((bLeft && !bPressLeftHand) || (!bLeft && !bPressRightHand))
		{
			continue;
		}
		const int32 Pitch = FCString::Atoi(*C[CPitch]);
		if (!KeyInfo.IsValidIndex(Pitch - PianoKeys::LowestPitch))
		{
			continue;
		}
		const double Start = FCString::Atod(*C[CStart]) / 1000.0;
		const double End = Start + FCString::Atod(*C[CHold]) / 1000.0;
		KeyInfo[Pitch - PianoKeys::LowestPitch].Holds.Add(FVector2D(Start, End));
		++Used;
	}
	for (FKeyInfo& K : KeyInfo)
	{
		K.Holds.Sort([](const FVector2D& A, const FVector2D& B) { return A.X < B.X; });
		K.Cursor = 0;
		K.HoldTouched.Init(false, K.Holds.Num());
		K.StrayPresses = 0;
		K.bWasContactDown = false;
	}
	UE_LOG(LogPianoKeyboard, Log, TEXT("[PianoKeyboard] %d notes from %s (right %s, left %s)"), Used, *Path,
		bPressRightHand ? TEXT("on") : TEXT("off"), bPressLeftHand ? TEXT("on") : TEXT("off"));
}

void APianoKeyboardActor::Tick(float DeltaSeconds)
{
	Super::Tick(DeltaSeconds);
	UPianoHandWristMotionComponent* Wrist = FindWrist();
	if (!Wrist || KeyInfo.Num() == 0)
	{
		return;
	}

	if (const UWorld* World = GetWorld())
	{
		APlayerController* PC = World->GetFirstPlayerController();
		if (PC && PressModeToggleKey.IsValid() && PC->WasInputKeyJustPressed(PressModeToggleKey))
		{
			TogglePressMode();
		}
	}

	const double T = Wrist->GetAnimationTime();
	if (T < LastTime - 0.001)   // the clip looped
	{
		if (PressMode == EPianoKeyPressMode::Contact)
		{
			LogContactStats(MaxTimeSeen);
			ContactStartTime = 0.0;
		}
		for (FKeyInfo& K : KeyInfo)
		{
			K.Cursor = 0;
			K.HoldTouched.Init(false, K.Holds.Num());
			K.StrayPresses = 0;
			K.bWasContactDown = false;
		}
		MaxTimeSeen = 0.0;
	}
	LastTime = T;
	MaxTimeSeen = FMath::Max(MaxTimeSeen, T);

	TArray<float> Contact;
	if (PressMode == EPianoKeyPressMode::Contact)
	{
		ContactTargets(Contact);
	}

	const float Step = DeltaSeconds / FMath::Max(PressRampSeconds, 0.001f);
	for (int32 I = 0; I < KeyInfo.Num(); ++I)
	{
		FKeyInfo& K = KeyInfo[I];
		while (K.Cursor < K.Holds.Num() && K.Holds[K.Cursor].Y < T)
		{
			++K.Cursor;
		}
		const bool bScheduled = K.Cursor < K.Holds.Num() && K.Holds[K.Cursor].X <= T;
		if (!K.Comp)
		{
			continue;
		}

		float NewAmount = K.Amount;
		if (PressMode == EPianoKeyPressMode::Contact)
		{
			// the key follows the finger directly (no ramp): it is where the fingertip pushed it
			NewAmount = Contact[I];
			const bool bDown = NewAmount >= ContactPressedFraction;
			if (bDown && bScheduled && K.HoldTouched.IsValidIndex(K.Cursor))
			{
				K.HoldTouched[K.Cursor] = true;
			}
			if (bDown && !K.bWasContactDown && !bScheduled)
			{
				++K.StrayPresses;
			}
			K.bWasContactDown = bDown;
		}
		else
		{
			const float Target = bScheduled ? 1.0f : 0.0f;
			NewAmount = Target > K.Amount ? FMath::Min(Target, K.Amount + Step) : FMath::Max(Target, K.Amount - Step);
		}
		if (!FMath::IsNearlyEqual(NewAmount, K.Amount, 1e-3f))
		{
			K.Amount = NewAmount;
			ApplyAmount(K);
		}
	}
}

void APianoKeyboardActor::ApplyAmount(FKeyInfo& K)
{
	// tilt about the hinge behind the key: the front edge drops PressDepthCm
	const float Angle = FMath::Atan2(PressDepthCm * K.Amount, K.PivotDepth);
	const FVector Hinge(K.PivotDepth, K.RestLocation.Y, K.RestLocation.Z);
	const FVector Arm = K.RestLocation - Hinge;
	// the key front is on -X from the hinge; a rotation of -Angle about +Y takes -X downward (-Z)
	const FQuat Q(FVector::YAxisVector, -Angle);
	K.Comp->SetRelativeRotation(Q);
	K.Comp->SetRelativeLocation(Hinge + Q.RotateVector(Arm));
}

void APianoKeyboardActor::ContactTargets(TArray<float>& OutTarget) const
{
	OutTarget.Init(0.0f, KeyInfo.Num());
	const USkeletalMeshComponent* Skel = HandActor ? HandActor->FindComponentByClass<USkeletalMeshComponent>() : nullptr;
	if (!Skel)
	{
		return;
	}
	// nail tip = _03 joint + measured distal length along the _03 bone (Docs/Kyungmin/Hand_Asset_Measurements.md)
	static const TCHAR* Fingers[5] = { TEXT("thumb"), TEXT("index"), TEXT("middle"), TEXT("ring"), TEXT("pinky") };
	static const float DistalCm[5] = { 2.59f, 2.13f, 1.98f, 1.80f, 1.92f };
	const FTransform ToLocal = GetActorTransform();
	const float WhiteLength = 15.0f;

	for (int32 F = 0; F < 5; ++F)
	{
		const FName B2(*FString::Printf(TEXT("%s_02_r"), Fingers[F]));
		const FName B3(*FString::Printf(TEXT("%s_03_r"), Fingers[F]));
		if (!Skel->DoesSocketExist(B3))
		{
			continue;
		}
		const FTransform X3 = Skel->GetSocketTransform(B3, RTS_World);
		const FVector P2 = Skel->GetSocketLocation(B2), P3 = X3.GetLocation();
		FVector Axis = X3.GetUnitAxis(EAxis::X);
		if (FVector::DotProduct(Axis, P3 - P2) < 0.0)
		{
			Axis = -Axis;
		}
		const FVector Tip = ToLocal.InverseTransformPosition(P3 + Axis * DistalCm[F]);
		const float Pad = Tip.Z - ContactPadDropCm;

		// black keys stand above the white ones: a fingertip over a black key presses that one only
		int32 Hit = INDEX_NONE;
		for (int32 Pass = 0; Pass < 2 && Hit == INDEX_NONE; ++Pass)
		{
			const bool bWantBlack = Pass == 0;
			float Best = TNumericLimits<float>::Max();
			for (int32 I = 0; I < KeyInfo.Num(); ++I)
			{
				const FKeyInfo& K = KeyInfo[I];
				if (K.bBlack != bWantBlack || Tip.X < K.FrontDepth - 0.3f || Tip.X > WhiteLength)
				{
					continue;
				}
				const float D = FMath::Abs(Tip.Y - K.Y);
				if (D <= K.HalfWidth + ContactLateralMarginCm && D < Best)
				{
					Best = D;
					Hit = I;
				}
			}
		}
		if (Hit == INDEX_NONE)
		{
			continue;
		}
		const FKeyInfo& K = KeyInfo[Hit];
		const float Sink = K.Top - Pad;                                    // how far the pad is below the key top
		const float DropHere = PressDepthCm * FMath::Max(K.PivotDepth - Tip.X, 1.0f) / K.PivotDepth;   // key travel at this depth
		if (Sink > 0.0f && DropHere > KINDA_SMALL_NUMBER)
		{
			OutTarget[Hit] = FMath::Max(OutTarget[Hit], FMath::Clamp(Sink / DropHere, 0.0f, 1.0f));
		}
	}
}

void APianoKeyboardActor::LogContactStats(double UpToTime) const
{
	int32 Notes[2] = { 0, 0 }, Touched[2] = { 0, 0 }, Stray = 0;
	for (const FKeyInfo& K : KeyInfo)
	{
		for (int32 H = 0; H < K.Holds.Num(); ++H)
		{
			if (K.Holds[H].X >= ContactStartTime && K.Holds[H].X <= UpToTime)
			{
				++Notes[K.bBlack ? 1 : 0];
				Touched[K.bBlack ? 1 : 0] += K.HoldTouched.IsValidIndex(H) && K.HoldTouched[H] ? 1 : 0;
			}
		}
		Stray += K.StrayPresses;
	}
	const int32 N = Notes[0] + Notes[1], Tch = Touched[0] + Touched[1];
	auto Pct = [](int32 A, int32 B) { return B > 0 ? 100.0 * A / B : 0.0; };
	UE_LOG(LogPianoKeyboard, Log, TEXT("[PianoKeyboard] contact %.1f - %.1f s: scheduled notes touched %d / %d (%.1f%%) - white %d / %d (%.1f%%), black %d / %d (%.1f%%); keys pressed with no note held: %d"),
		ContactStartTime, UpToTime, Tch, N, Pct(Tch, N), Touched[0], Notes[0], Pct(Touched[0], Notes[0]), Touched[1], Notes[1], Pct(Touched[1], Notes[1]), Stray);
}

void APianoKeyboardActor::EndPlay(const EEndPlayReason::Type EndPlayReason)
{
	if (PressMode == EPianoKeyPressMode::Contact && ContactStartTime >= 0.0 && LastTime > ContactStartTime)
	{
		LogContactStats(LastTime);
	}
	Super::EndPlay(EndPlayReason);
}

void APianoKeyboardActor::TogglePressMode()
{
	SetPressMode(PressMode == EPianoKeyPressMode::Contact ? EPianoKeyPressMode::Schedule : EPianoKeyPressMode::Contact);
}

void APianoKeyboardActor::SetPressMode(EPianoKeyPressMode NewMode)
{
	if (NewMode == PressMode)
	{
		return;
	}
	const bool bPlaying = GetWorld() && GetWorld()->IsGameWorld();
	if (PressMode == EPianoKeyPressMode::Contact && bPlaying && ContactStartTime >= 0.0 && LastTime > ContactStartTime)
	{
		LogContactStats(LastTime);   // statistics of the Contact stretch that ends here
	}
	PressMode = NewMode;
	if (PressMode == EPianoKeyPressMode::Contact)
	{
		// statistics restart from now
		ContactStartTime = FMath::Max(LastTime, 0.0);
		for (FKeyInfo& K : KeyInfo)
		{
			K.HoldTouched.Init(false, K.Holds.Num());
			K.StrayPresses = 0;
			K.bWasContactDown = false;
		}
	}
	else
	{
		ContactStartTime = -1.0;
	}
	if (bPlaying && GEngine)
	{
		GEngine->AddOnScreenDebugMessage(int32(GetUniqueID()), 3.0f, FColor::Orange,
			FString::Printf(TEXT("Key press: %s  (%s)"),
				PressMode == EPianoKeyPressMode::Contact ? TEXT("CONTACT - keys follow the fingertips") : TEXT("SCHEDULE - keys follow the fingering"),
				*PressModeToggleKey.ToString()));
	}
	UE_LOG(LogPianoKeyboard, Log, TEXT("[PianoKeyboard] press mode %s"), PressMode == EPianoKeyPressMode::Contact ? TEXT("Contact") : TEXT("Schedule"));
}

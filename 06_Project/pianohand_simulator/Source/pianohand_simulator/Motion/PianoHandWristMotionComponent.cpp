#include "PianoHandWristMotionComponent.h"
#include "../pianohand_simulator.h"
#include "../Flesh/PianoHandFleshInput.h"

#include "Animation/AnimSingleNodeInstance.h"
#include "Components/SkeletalMeshComponent.h"
#include "Engine/Engine.h"
#include "Engine/SkeletalMesh.h"
#include "Engine/World.h"
#include "EngineUtils.h"
#include "GameFramework/PlayerController.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "ReferenceSkeleton.h"

DEFINE_LOG_CATEGORY_STATIC(LogPianoHandWrist, Log, All);

UPianoHandWristMotionComponent::UPianoHandWristMotionComponent()
{
	PrimaryComponentTick.bCanEverTick = true;
	PrimaryComponentTick.bStartWithTickEnabled = true;
	// move the actors before the animation, the deformer and the Flesh solver read their transforms this frame
	PrimaryComponentTick.TickGroup = TG_PrePhysics;
}

void UPianoHandWristMotionComponent::BeginPlay()
{
	Super::BeginPlay();

	AActor* Owner = GetOwner();
	SkelComp = Owner ? Owner->FindComponentByClass<USkeletalMeshComponent>() : nullptr;

	bReady = LoadCsv() && BuildHandFrame();
	if (!bReady)
	{
		return;
	}

	Moved.Reset();
	Moved.Emplace(Owner, Owner->GetActorLocation());
	if (bMoveFleshActors)
	{
		for (TActorIterator<AActor> It(GetWorld()); It; ++It)
		{
			if (*It != Owner && It->FindComponentByClass<UPianoHandFleshInputComponent>())
			{
				Moved.Emplace(*It, It->GetActorLocation());
				UE_LOG(LogPianoHandWrist, Log, TEXT("[WristMotion] moves Flesh actor %s with the hand"), *It->GetActorNameOrLabel());
			}
		}
	}
	for (AActor* A : MoveWith)
	{
		if (A && !Moved.ContainsByPredicate([A](const auto& P) { return P.Key.Get() == A; }))
		{
			Moved.Emplace(A, A->GetActorLocation());
		}
	}
	Camera = TPair<TWeakObjectPtr<AActor>, FVector>(FollowCamera.Get(), FollowCamera ? FollowCamera->GetActorLocation() : FVector::ZeroVector);
	PlaceInSourceFrame();

	UE_LOG(LogPianoHandWrist, Log, TEXT("[WristMotion] ready: %d keys, %s (press %s in Play to toggle)"),
		Keys.Num(), bEnabled ? TEXT("ON") : TEXT("OFF"), *ToggleKey.ToString());
}

void UPianoHandWristMotionComponent::EndPlay(const EEndPlayReason::Type EndPlayReason)
{
	if (bApplied)
	{
		ApplyOffset(FVector::ZeroVector);
	}
	Super::EndPlay(EndPlayReason);
}

bool UPianoHandWristMotionComponent::LoadCsv()
{
	FString Path = WristCsv;
	if (FPaths::IsRelative(Path))
	{
		Path = FPaths::Combine(FPaths::ProjectDir(), Path);
	}
	TArray<FString> Lines;
	if (!FFileHelper::LoadFileToStringArray(Lines, *Path) || Lines.Num() < 2)
	{
		UE_LOG(LogPianoHandWrist, Warning, TEXT("[WristMotion] cannot read %s - wrist motion disabled"), *Path);
		return false;
	}

	// header: frame,time_ms,x_cm,y_cm,z_cm,yaw_deg,pitch_deg,roll_deg
	TArray<FString> Head;
	Lines[0].ParseIntoArray(Head, TEXT(","));
	const int32 ColT = Head.IndexOfByKey(TEXT("time_ms"));
	const int32 ColX = Head.IndexOfByKey(TEXT("x_cm"));
	const int32 ColY = Head.IndexOfByKey(TEXT("y_cm"));
	const int32 ColZ = Head.IndexOfByKey(TEXT("z_cm"));
	if (ColT < 0 || ColX < 0 || ColY < 0 || ColZ < 0)
	{
		UE_LOG(LogPianoHandWrist, Warning, TEXT("[WristMotion] %s: missing time_ms / x_cm / y_cm / z_cm columns"), *Path);
		return false;
	}
	const int32 Need = FMath::Max(FMath::Max(ColT, ColX), FMath::Max(ColY, ColZ));

	Keys.Reset(Lines.Num() - 1);
	FVector Sum = FVector::ZeroVector;
	for (int32 L = 1; L < Lines.Num(); ++L)
	{
		TArray<FString> Cells;
		Lines[L].ParseIntoArray(Cells, TEXT(","));
		if (Cells.Num() <= Need)
		{
			continue;
		}
		FWristKey K;
		K.TimeSeconds = FCString::Atod(*Cells[ColT]) / 1000.0;
		K.Ik = FVector(FCString::Atod(*Cells[ColX]), FCString::Atod(*Cells[ColY]), FCString::Atod(*Cells[ColZ]));
		Sum += K.Ik;
		Keys.Add(K);
	}
	if (Keys.Num() < 2)
	{
		UE_LOG(LogPianoHandWrist, Warning, TEXT("[WristMotion] %s: no data rows"), *Path);
		return false;
	}

	const FVector Origin = bOriginAtFirstFrame ? Keys[0].Ik : Sum / Keys.Num();
	IkOrigin = Origin;
	FVector Lo(TNumericLimits<double>::Max()), Hi(TNumericLimits<double>::Lowest());
	for (FWristKey& K : Keys)
	{
		K.Ik -= Origin;
		Lo = Lo.ComponentMin(K.Ik);
		Hi = Hi.ComponentMax(K.Ik);
	}
	UE_LOG(LogPianoHandWrist, Log, TEXT("[WristMotion] %s: %d keys, %.1f s, range depth %.1f / height %.1f / lateral %.1f cm"),
		*Path, Keys.Num(), Keys.Last().TimeSeconds, Hi.X - Lo.X, Hi.Y - Lo.Y, Hi.Z - Lo.Z);
	return true;
}

bool UPianoHandWristMotionComponent::BuildHandFrame()
{
	USkeletalMeshComponent* Comp = SkelComp.Get();
	const USkeletalMesh* Mesh = Comp ? Comp->GetSkeletalMeshAsset() : nullptr;
	if (!Mesh)
	{
		UE_LOG(LogPianoHandWrist, Warning, TEXT("[WristMotion] owner has no skeletal mesh - wrist motion disabled"));
		return false;
	}

	// component-space reference pose (parents always come before children in the reference skeleton)
	const FReferenceSkeleton& Ref = Mesh->GetRefSkeleton();
	const TArray<FTransform>& Local = Ref.GetRefBonePose();
	TArray<FTransform> CS;
	CS.SetNum(Local.Num());
	for (int32 I = 0; I < Local.Num(); ++I)
	{
		const int32 P = Ref.GetParentIndex(I);
		CS[I] = P >= 0 ? Local[I] * CS[P] : Local[I];
	}
	auto Pos = [&](const TCHAR* Name, FVector& Out) -> bool
	{
		const int32 I = Ref.FindBoneIndex(FName(Name));
		if (I == INDEX_NONE)
		{
			UE_LOG(LogPianoHandWrist, Warning, TEXT("[WristMotion] bone %s not found - wrist motion disabled"), Name);
			return false;
		}
		Out = CS[I].GetLocation();
		return true;
	};
	FVector Hand, Mid1, Mid3, Idx1, Pnk1;
	if (!Pos(TEXT("hand_r"), Hand) || !Pos(TEXT("middle_01_r"), Mid1) || !Pos(TEXT("middle_03_r"), Mid3)
		|| !Pos(TEXT("index_01_r"), Idx1) || !Pos(TEXT("pinky_01_r"), Pnk1))
	{
		return false;
	}

	const FVector Fwd = (Mid1 - Hand).GetSafeNormal();
	FVector Across = Pnk1 - Idx1;
	Across = (Across - Fwd * FVector::DotProduct(Across, Fwd)).GetSafeNormal();
	FVector Up = FVector::CrossProduct(Fwd, Across);
	// the reference-pose middle finger curls toward the palm: the dorsal side is away from its 03 joint
	if (FVector::DotProduct(Mid3 - Mid1, Up) > 0.0)
	{
		Up = -Up;
	}

	// TransformVector (with scale), not NoScale: on a mirrored hand (negative scale) the rotation alone gives the wrong
	// side; with the scale each axis keeps its meaning (fingers / back of the hand / pinky side)
	const FTransform& ToWorld = Comp->GetComponentTransform();
	HandBaseWorld = ToWorld.TransformPosition(Hand);
	AxisDepth = ToWorld.TransformVector(Fwd).GetSafeNormal();
	AxisLateral = ToWorld.TransformVector(Across).GetSafeNormal();
	AxisHeight = ToWorld.TransformVector(Up).GetSafeNormal();
	UE_LOG(LogPianoHandWrist, Log, TEXT("[WristMotion] world axes: depth %s, height %s, lateral(pinky +) %s"),
		*AxisDepth.ToCompactString(), *AxisHeight.ToCompactString(), *AxisLateral.ToCompactString());
	return true;
}

void UPianoHandWristMotionComponent::PlaceInSourceFrame()
{
	if (!IkFrameSource)
	{
		return;
	}
	UPianoHandWristMotionComponent* Src = IkFrameSource->FindComponentByClass<UPianoHandWristMotionComponent>();
	FVector O, D, H, L;
	if (!Src || Src == this || !Src->GetIkFrame(O, D, H, L))
	{
		UE_LOG(LogPianoHandWrist, Warning, TEXT("[WristMotion] IkFrameSource %s has no usable wrist motion - %s stays where it is placed"),
			*IkFrameSource->GetActorNameOrLabel(), *GetOwner()->GetActorNameOrLabel());
		return;
	}
	// where this hand's path centre lies in the shared IK frame -> move this hand (and what it moves) there
	const FVector P = IkOrigin + IkFrameOffsetCm;
	const FVector Want = O + D * P.X + H * P.Y + L * P.Z;
	const FVector Delta = Want - HandBaseWorld;
	for (auto& M : Moved)
	{
		if (AActor* A = M.Key.Get())
		{
			M.Value += Delta;
			A->SetActorLocation(M.Value, false, nullptr, ETeleportType::TeleportPhysics);
		}
	}
	HandBaseWorld += Delta;
	// move along the source's axes (its AxisGain signs included): both CSVs are in the same IK world frame
	AxisDepth = D;
	AxisHeight = H;
	AxisLateral = L;
	AxisGain = FVector(1.0, 1.0, 1.0);
	UE_LOG(LogPianoHandWrist, Log, TEXT("[WristMotion] %s placed in the IK frame of %s: moved %.1f cm (%s)"),
		*GetOwner()->GetActorNameOrLabel(), *IkFrameSource->GetActorNameOrLabel(), Delta.Size(), *Delta.ToCompactString());
}

FVector UPianoHandWristMotionComponent::SampleIk(double T) const
{
	if (T <= Keys[0].TimeSeconds)
	{
		return Keys[0].Ik;
	}
	if (T >= Keys.Last().TimeSeconds)
	{
		return Keys.Last().Ik;
	}
	// keys are evenly spaced (30 fps) - jump close, then walk
	const double Dt = (Keys.Last().TimeSeconds - Keys[0].TimeSeconds) / (Keys.Num() - 1);
	int32 I = FMath::Clamp(int32((T - Keys[0].TimeSeconds) / Dt), 0, Keys.Num() - 2);
	while (I > 0 && Keys[I].TimeSeconds > T) { --I; }
	while (I < Keys.Num() - 2 && Keys[I + 1].TimeSeconds < T) { ++I; }
	const double A = (T - Keys[I].TimeSeconds) / FMath::Max(1e-6, Keys[I + 1].TimeSeconds - Keys[I].TimeSeconds);
	return FMath::Lerp(Keys[I].Ik, Keys[I + 1].Ik, FMath::Clamp(A, 0.0, 1.0));
}

bool UPianoHandWristMotionComponent::GetIkFrame(FVector& OutOrigin, FVector& OutDepth, FVector& OutHeight, FVector& OutLateral)
{
	if (!bReady)
	{
		// editor (or before BeginPlay): build what is needed now; BeginPlay builds it again for Play
		AActor* Owner = GetOwner();
		SkelComp = Owner ? Owner->FindComponentByClass<USkeletalMeshComponent>() : nullptr;
		if (Keys.Num() < 2 && !LoadCsv())
		{
			return false;
		}
		if (!BuildHandFrame())
		{
			return false;
		}
	}
	auto Sgn = [](double G) { return G < 0.0 ? -1.0 : 1.0; };
	OutDepth = AxisDepth * Sgn(AxisGain.X);
	OutHeight = AxisHeight * Sgn(AxisGain.Y);
	OutLateral = AxisLateral * Sgn(AxisGain.Z);
	OutOrigin = HandBaseWorld - (OutDepth * IkOrigin.X + OutHeight * IkOrigin.Y + OutLateral * IkOrigin.Z);
	return true;
}

double UPianoHandWristMotionComponent::GetAnimationTime() const
{
	if (const USkeletalMeshComponent* Comp = SkelComp.Get())
	{
		if (const UAnimSingleNodeInstance* Single = const_cast<USkeletalMeshComponent*>(Comp)->GetSingleNodeInstance())
		{
			return Single->GetCurrentTime();
		}
	}
	return OwnClock;
}

double UPianoHandWristMotionComponent::AnimationTime(float DeltaTime)
{
	// follow the clip the hand is actually playing (also holds still during the Flesh calibration at the start)
	if (USkeletalMeshComponent* Comp = SkelComp.Get())
	{
		if (UAnimSingleNodeInstance* Single = Comp->GetSingleNodeInstance())
		{
			return Single->GetCurrentTime();
		}
	}
	OwnClock += DeltaTime;
	return FMath::Fmod(OwnClock, Keys.Last().TimeSeconds);
}

void UPianoHandWristMotionComponent::ApplyOffset(const FVector& WorldOffset)
{
	for (const auto& P : Moved)
	{
		if (AActor* A = P.Key.Get())
		{
			A->SetActorLocation(P.Value + WorldOffset, false, nullptr, ETeleportType::None);
		}
	}
	if (AActor* Cam = Camera.Key.Get())
	{
		Cam->SetActorLocation(Camera.Value + WorldOffset * CameraFollow, false, nullptr, ETeleportType::None);
	}
}

void UPianoHandWristMotionComponent::SetWristMotionEnabled(bool bOn)
{
	bEnabled = bOn;
	if (bShowStatus && GEngine)
	{
		GEngine->AddOnScreenDebugMessage(int32(GetUniqueID()), 3.0f, bOn ? FColor::Green : FColor::Yellow,
			FString::Printf(TEXT("Wrist motion %s  (%s)"), bOn ? TEXT("ON") : TEXT("OFF"), *ToggleKey.ToString()));
	}
	UE_LOG(LogPianoHandWrist, Log, TEXT("[WristMotion] %s"), bOn ? TEXT("ON") : TEXT("OFF"));
}

void UPianoHandWristMotionComponent::TickComponent(float DeltaTime, ELevelTick TickType, FActorComponentTickFunction* ThisTickFunction)
{
	Super::TickComponent(DeltaTime, TickType, ThisTickFunction);
	if (!bReady)
	{
		return;
	}

	if (UWorld* World = GetWorld())
	{
		APlayerController* PC = World->GetFirstPlayerController();
		if (PC && ToggleKey.IsValid() && PC->WasInputKeyJustPressed(ToggleKey))
		{
			SetWristMotionEnabled(!bEnabled);
		}
	}

	if (!bEnabled)
	{
		if (bApplied)
		{
			ApplyOffset(FVector::ZeroVector);
			Smoothed = FVector::ZeroVector;
			bApplied = false;
		}
		return;
	}

	const FVector Ik = SampleIk(AnimationTime(DeltaTime));
	const FVector Target = MotionScale * (AxisDepth * (AxisGain.X * Ik.X) + AxisHeight * (AxisGain.Y * Ik.Y) + AxisLateral * (AxisGain.Z * Ik.Z));
	if (SmoothingSeconds > 0.0f && bApplied)
	{
		Smoothed += (Target - Smoothed) * (1.0 - FMath::Exp(-DeltaTime / SmoothingSeconds));
	}
	else
	{
		Smoothed = Target;
	}
	ApplyOffset(Smoothed);
	bApplied = true;
}

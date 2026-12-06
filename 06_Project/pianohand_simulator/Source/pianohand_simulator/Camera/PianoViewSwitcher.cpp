#include "PianoViewSwitcher.h"
#include "../pianohand_simulator.h"
#include "../Piano/PianoKeyboardActor.h"

#include "Camera/CameraComponent.h"
#include "Components/SceneComponent.h"
#include "Components/SkeletalMeshComponent.h"
#include "Engine/Engine.h"
#include "Engine/World.h"
#include "GameFramework/PlayerController.h"

DEFINE_LOG_CATEGORY_STATIC(LogPianoView, Log, All);

namespace
{
	bool HandPoint(const AActor* Hand, FName Bone, FVector& Out)
	{
		const USkeletalMeshComponent* Skel = Hand ? Hand->FindComponentByClass<USkeletalMeshComponent>() : nullptr;
		if (!Skel)
		{
			return false;
		}
		Out = Skel->DoesSocketExist(Bone) ? Skel->GetSocketLocation(Bone) : Skel->GetComponentLocation();
		return true;
	}
}

APianoViewSwitcher::APianoViewSwitcher()
{
	PrimaryActorTick.bCanEverTick = true;
	PrimaryActorTick.TickGroup = TG_PostUpdateWork;   // after the hand animation and the wrist motion moved this frame
	RootComponent = CreateDefaultSubobject<USceneComponent>(TEXT("Root"));
	SideCamera = CreateDefaultSubobject<UCameraComponent>(TEXT("SideCamera"));
	SideCamera->SetupAttachment(RootComponent);
	SideCamera->bConstrainAspectRatio = false;
}

void APianoViewSwitcher::BeginPlay()
{
	Super::BeginPlay();
	SideCamera->SetFieldOfView(SideFieldOfView);
	bHasPose = false;
	SweepT = 1.0f;
	UE_LOG(LogPianoView, Log, TEXT("[PianoView] ready: %s = left hand in front, %s = right hand in front, %s = main view | hands %s + %s"),
		*LeftFrontViewKey.ToString(), *RightFrontViewKey.ToString(), *MainViewKey.ToString(),
		*GetNameSafe(HandActor.Get()), *GetNameSafe(LeftHandActor.Get()));
}

bool APianoViewSwitcher::ComputeSidePose(EPianoSideView View, FVector& OutLocation, FVector& OutAim) const
{
	FVector R, L;
	if (!HandPoint(HandActor, TargetBone, R))
	{
		return false;
	}
	if (!HandPoint(LeftHandActor, TargetBone, L))
	{
		L = R;
	}
	const FTransform Frame = PianoActor ? PianoActor->GetActorTransform() : HandActor->GetActorTransform();
	const FVector Depth = Frame.GetUnitAxis(EAxis::X), Up = Frame.GetUnitAxis(EAxis::Z);
	const APianoKeyboardActor* Keyboard = Cast<APianoKeyboardActor>(PianoActor);
	const FVector Higher = Keyboard ? Keyboard->GetHigherKeysDirection() : Frame.GetUnitAxis(EAxis::Y);

	const bool bLeft = View == EPianoSideView::LeftInFront;
	const FVector Near = bLeft ? L : R, Far = bLeft ? R : L;
	// outward = from the far hand past the near one along the keys; hands on the same spot: left = lower keys
	const double Along = FVector::DotProduct(Near - Far, Higher);
	const FVector Out = FMath::Abs(Along) > 1.0 ? Higher * FMath::Sign(Along) : (bLeft ? -Higher : Higher);

	OutLocation = Near + Depth * NearHandOffsetCm.X + Out * NearHandOffsetCm.Y + Up * NearHandOffsetCm.Z;
	OutAim = (R + L) * 0.5 + Depth * AimOffsetCm.X + Higher * AimOffsetCm.Y + Up * AimOffsetCm.Z;
	return true;
}

void APianoViewSwitcher::Tick(float DeltaSeconds)
{
	Super::Tick(DeltaSeconds);

	if (APlayerController* PC = GetWorld() ? GetWorld()->GetFirstPlayerController() : nullptr)
	{
		if (LeftFrontViewKey.IsValid() && PC->WasInputKeyJustPressed(LeftFrontViewKey))
		{
			ShowSideView(EPianoSideView::LeftInFront);
		}
		else if (RightFrontViewKey.IsValid() && PC->WasInputKeyJustPressed(RightFrontViewKey))
		{
			ShowSideView(EPianoSideView::RightInFront);
		}
		else if (MainViewKey.IsValid() && PC->WasInputKeyJustPressed(MainViewKey))
		{
			ShowMainView();
		}
	}

	// keep following even in the main view, so switching starts from where the hands are now
	FVector Location, Aim;
	if (!ComputeSidePose(Side, Location, Aim))
	{
		return;
	}
	if (!bHasPose || FollowSmoothingSeconds <= 0.0f)
	{
		SmoothedLocation = Location;
		SmoothedAim = Aim;
		bHasPose = true;
	}
	else
	{
		const double A = 1.0 - FMath::Exp(-DeltaSeconds / FollowSmoothingSeconds);
		SmoothedLocation += (Location - SmoothedLocation) * A;
		SmoothedAim += (Aim - SmoothedAim) * A;
	}

	ShownLocation = SmoothedLocation;
	ShownAim = SmoothedAim;
	if (SweepT < 1.0f)
	{
		SweepT = FMath::Min(1.0f, SweepT + DeltaSeconds / FMath::Max(BlendSeconds, 0.001f));
		const float E = FMath::SmoothStep(0.0f, 1.0f, SweepT);
		ShownLocation = FMath::Lerp(SweepFromLocation, SmoothedLocation, E);
		ShownAim = FMath::Lerp(SweepFromAim, SmoothedAim, E);
	}
	const FVector Up = PianoActor ? PianoActor->GetActorUpVector() : FVector::UpVector;
	SideCamera->SetWorldLocationAndRotation(ShownLocation, FRotationMatrix::MakeFromXZ(ShownAim - ShownLocation, Up).Rotator());   // no roll
	SideCamera->SetFieldOfView(SideFieldOfView);
}

void APianoViewSwitcher::ShowSideView(EPianoSideView View)
{
	APlayerController* PC = GetWorld() ? GetWorld()->GetFirstPlayerController() : nullptr;
	if (!PC)
	{
		return;
	}
	if (bSide && View != Side && bHasPose)
	{
		// already on the other side camera: sweep across from where it is now
		SweepFromLocation = ShownLocation;
		SweepFromAim = ShownAim;
		SweepT = BlendSeconds > 0.0f ? 0.0f : 1.0f;
	}
	else if (!bSide)
	{
		SweepT = 1.0f;   // the camera manager blends from the main camera
	}
	if (View != Side)
	{
		bHasPose = false;   // jump the follow to the new side (the sweep or the camera blend hides the jump)
	}
	Side = View;
	if (!bSide)
	{
		PC->SetViewTargetWithBlend(this, BlendSeconds, VTBlend_Cubic);
	}
	bSide = true;
	if (GEngine)
	{
		const bool bLeft = View == EPianoSideView::LeftInFront;
		GEngine->AddOnScreenDebugMessage(int32(GetUniqueID()), 2.0f, FColor::Cyan, FString::Printf(TEXT("Side view: %s hand in front (%s / %s / %s = main)"),
			bLeft ? TEXT("left") : TEXT("right"), *LeftFrontViewKey.ToString(), *RightFrontViewKey.ToString(), *MainViewKey.ToString()));
	}
}

void APianoViewSwitcher::ShowMainView()
{
	APlayerController* PC = GetWorld() ? GetWorld()->GetFirstPlayerController() : nullptr;
	if (!PC || !MainCamera)
	{
		return;
	}
	PC->SetViewTargetWithBlend(MainCamera, BlendSeconds, VTBlend_Cubic);
	bSide = false;
	if (GEngine)
	{
		GEngine->AddOnScreenDebugMessage(int32(GetUniqueID()), 2.0f, FColor::Cyan, FString::Printf(TEXT("Main view (%s = left hand in front, %s = right hand in front)"),
			*LeftFrontViewKey.ToString(), *RightFrontViewKey.ToString()));
	}
}

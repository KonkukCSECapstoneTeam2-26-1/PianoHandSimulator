#include "PianoViewSwitcher.h"
#include "../pianohand_simulator.h"

#include "Camera/CameraComponent.h"
#include "Components/SceneComponent.h"
#include "Components/SkeletalMeshComponent.h"
#include "Engine/Engine.h"
#include "Engine/World.h"
#include "GameFramework/PlayerController.h"

DEFINE_LOG_CATEGORY_STATIC(LogPianoView, Log, All);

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
	UE_LOG(LogPianoView, Log, TEXT("[PianoView] ready: %s = side view, %s = main view"), *SideViewKey.ToString(), *MainViewKey.ToString());
}

bool APianoViewSwitcher::ComputeSidePose(FVector& OutLocation, FRotator& OutAim) const
{
	const USkeletalMeshComponent* Skel = HandActor ? HandActor->FindComponentByClass<USkeletalMeshComponent>() : nullptr;
	if (!Skel)
	{
		return false;
	}
	const FVector Target = Skel->DoesSocketExist(TargetBone) ? Skel->GetSocketLocation(TargetBone) : Skel->GetComponentLocation();
	const FTransform Frame = PianoActor ? PianoActor->GetActorTransform() : HandActor->GetActorTransform();
	const FVector Depth = Frame.GetUnitAxis(EAxis::X), Lateral = Frame.GetUnitAxis(EAxis::Y), Up = Frame.GetUnitAxis(EAxis::Z);
	auto InFrame = [&](const FVector& V) { return Depth * V.X + Lateral * V.Y + Up * V.Z; };
	OutLocation = Target + InFrame(SideOffsetCm);
	const FVector Aim = Target + InFrame(AimOffsetCm);
	OutAim = FRotationMatrix::MakeFromXZ(Aim - OutLocation, Up).Rotator();   // no roll: keep the keyboard's up
	return true;
}

void APianoViewSwitcher::Tick(float DeltaSeconds)
{
	Super::Tick(DeltaSeconds);

	if (APlayerController* PC = GetWorld() ? GetWorld()->GetFirstPlayerController() : nullptr)
	{
		if (SideViewKey.IsValid() && PC->WasInputKeyJustPressed(SideViewKey))
		{
			ShowSideView();
		}
		else if (MainViewKey.IsValid() && PC->WasInputKeyJustPressed(MainViewKey))
		{
			ShowMainView();
		}
	}

	// keep following even in the main view, so switching starts from where the hand is now
	FVector Location;
	FRotator Rotation;
	if (!ComputeSidePose(Location, Rotation))
	{
		return;
	}
	const FVector Aim = Location + Rotation.Vector() * 100.0;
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
	const FVector Up = PianoActor ? PianoActor->GetActorUpVector() : FVector::UpVector;
	SideCamera->SetWorldLocationAndRotation(SmoothedLocation, FRotationMatrix::MakeFromXZ(SmoothedAim - SmoothedLocation, Up).Rotator());
	SideCamera->SetFieldOfView(SideFieldOfView);
}

void APianoViewSwitcher::ShowSideView()
{
	APlayerController* PC = GetWorld() ? GetWorld()->GetFirstPlayerController() : nullptr;
	if (!PC)
	{
		return;
	}
	PC->SetViewTargetWithBlend(this, BlendSeconds, VTBlend_Cubic);
	bSide = true;
	if (GEngine)
	{
		GEngine->AddOnScreenDebugMessage(int32(GetUniqueID()), 2.0f, FColor::Cyan, TEXT("Side view (") + MainViewKey.ToString() + TEXT(" = main view)"));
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
		GEngine->AddOnScreenDebugMessage(int32(GetUniqueID()), 2.0f, FColor::Cyan, TEXT("Main view (") + SideViewKey.ToString() + TEXT(" = side view)"));
	}
}

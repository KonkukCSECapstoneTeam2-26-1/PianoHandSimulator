// Play-time camera switch: two side cameras that follow both hands along the keyboard.
//
// Place one in the level (Scripts/add_view_switcher.py). In Play:
//     LeftFrontViewKey  (default 2) -> side camera beyond the LEFT hand (low keys): left hand in front, right hand behind
//     RightFrontViewKey (default 3) -> side camera beyond the RIGHT hand (high keys): right hand in front, left behind
//     MainViewKey       (default 1) -> blend back to MainCamera (PH_PlayCamera)
// Both side cameras sit a little outside and above the near hand and aim at the middle of the two hands, so both hands
// stay in the picture; they keep following the hands. Switching 2 <-> 3 sweeps the camera across in BlendSeconds.
// Offsets are in the keyboard's frame (PH_Piano: X depth into the piano, Z up; the lateral one points away from the
// other hand), so they stay right whatever the level's orientation. Without LeftHandActor both views look at the right hand.

#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "InputCoreTypes.h"
#include "PianoViewSwitcher.generated.h"

class UCameraComponent;

UENUM(BlueprintType)
enum class EPianoSideView : uint8
{
	/** From beyond the left hand: left hand in front. */
	LeftInFront,
	/** From beyond the right hand: right hand in front. */
	RightInFront,
};

UCLASS()
class PIANOHAND_SIMULATOR_API APianoViewSwitcher : public AActor
{
	GENERATED_BODY()

public:
	APianoViewSwitcher();

	/** The right hand (PH_MH_Hand). */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoView")
	TObjectPtr<AActor> HandActor;

	/** The left hand (PH_MH_Hand_L). Empty = one-hand scene. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoView")
	TObjectPtr<AActor> LeftHandActor;

	/** The keyboard (PH_Piano): its axes give depth / lateral / up. Without it the right hand actor's axes are used. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoView")
	TObjectPtr<AActor> PianoActor;

	/** The normal view to return to (PH_PlayCamera). */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoView")
	TObjectPtr<AActor> MainCamera;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoView")
	FKey LeftFrontViewKey = EKeys::Two;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoView")
	FKey RightFrontViewKey = EKeys::Three;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoView")
	FKey MainViewKey = EKeys::One;

	/** Bone tracked on each hand (both hands use the right-hand skeleton). */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoView|Side")
	FName TargetBone = TEXT("middle_02_r");

	/** Camera offset from the NEAR hand (cm): X depth (+ into the piano, - = player side), Y outward (away from the other
	 *  hand, along the keys), Z up. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoView|Side")
	FVector NearHandOffsetCm = FVector(-12.0, 30.0, 18.0);

	/** Aim point shift from the middle of the two hands (cm): X depth, Y toward higher keys, Z up. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoView|Side")
	FVector AimOffsetCm = FVector(1.0, 0.0, -2.0);

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoView|Side", meta = (ClampMin = "10.0", ClampMax = "120.0"))
	float SideFieldOfView = 60.0f;

	/** Follow smoothing time constant (s). 0 = locked to the hands. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoView|Side", meta = (ClampMin = "0.0", ClampMax = "1.0"))
	float FollowSmoothingSeconds = 0.15f;

	/** Blend time when switching views (s): main <-> side, and the sweep between the two side views. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoView", meta = (ClampMin = "0.0", ClampMax = "3.0"))
	float BlendSeconds = 0.6f;

	UFUNCTION(BlueprintCallable, Category = "PianoView")
	void ShowSideView(EPianoSideView View);

	UFUNCTION(BlueprintCallable, Category = "PianoView")
	void ShowMainView();

	UFUNCTION(BlueprintPure, Category = "PianoView")
	bool IsSideView() const { return bSide; }

	virtual void Tick(float DeltaSeconds) override;

protected:
	virtual void BeginPlay() override;

private:
	UPROPERTY(VisibleAnywhere, Category = "PianoView")
	TObjectPtr<UCameraComponent> SideCamera;

	/** Camera location and aim point for View, from where the hands are now. */
	bool ComputeSidePose(EPianoSideView View, FVector& OutLocation, FVector& OutAim) const;

	EPianoSideView Side = EPianoSideView::LeftInFront;
	bool bSide = false;
	bool bHasPose = false;
	FVector SmoothedLocation = FVector::ZeroVector;
	FVector SmoothedAim = FVector::ZeroVector;
	// sweep between the two side views
	float SweepT = 1.0f;
	FVector SweepFromLocation = FVector::ZeroVector;
	FVector SweepFromAim = FVector::ZeroVector;
	FVector ShownLocation = FVector::ZeroVector;
	FVector ShownAim = FVector::ZeroVector;
};

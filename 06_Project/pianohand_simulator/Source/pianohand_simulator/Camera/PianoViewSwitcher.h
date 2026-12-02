// Play-time camera switch: a side camera that follows the right hand along the keyboard.
//
// Place one in the level (Scripts/add_view_switcher.py). In Play:
//     SideViewKey (default 2) -> blend to the side camera, which keeps following the hand
//     MainViewKey (default 1) -> blend back to MainCamera (PH_PlayCamera)
// The side camera sits on the low-pitch (thumb) side of the hand, low over the keys, and looks along the keyboard at
// the hand, so the fingers are seen from the side. Offsets are in the keyboard's frame (PH_Piano: X depth into the
// piano, Y toward higher keys, Z up), so they stay right whatever the level's orientation.

#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "InputCoreTypes.h"
#include "PianoViewSwitcher.generated.h"

class UCameraComponent;

UCLASS()
class PIANOHAND_SIMULATOR_API APianoViewSwitcher : public AActor
{
	GENERATED_BODY()

public:
	APianoViewSwitcher();

	/** The hand to follow (PH_MH_Hand). */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoView")
	TObjectPtr<AActor> HandActor;

	/** The keyboard (PH_Piano): its axes give depth / lateral / up. Without it the hand actor's axes are used. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoView")
	TObjectPtr<AActor> PianoActor;

	/** The normal view to return to (PH_PlayCamera). */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoView")
	TObjectPtr<AActor> MainCamera;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoView")
	FKey SideViewKey = EKeys::Two;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoView")
	FKey MainViewKey = EKeys::One;

	/** Bone the camera aims at. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoView|Side")
	FName TargetBone = TEXT("middle_02_r");

	/** Camera offset from the target in the keyboard frame (cm): X depth (+ into the piano), Y lateral (- = lower keys / thumb side), Z up. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoView|Side")
	FVector SideOffsetCm = FVector(-3.0, -30.0, 5.0);

	/** Aim point shift from the target bone, same frame (cm). */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoView|Side")
	FVector AimOffsetCm = FVector(1.0, 0.0, -2.0);

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoView|Side", meta = (ClampMin = "10.0", ClampMax = "120.0"))
	float SideFieldOfView = 60.0f;

	/** Follow smoothing time constant (s). 0 = locked to the hand. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoView|Side", meta = (ClampMin = "0.0", ClampMax = "1.0"))
	float FollowSmoothingSeconds = 0.15f;

	/** Blend time when switching views (s). */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoView", meta = (ClampMin = "0.0", ClampMax = "3.0"))
	float BlendSeconds = 0.6f;

	UFUNCTION(BlueprintCallable, Category = "PianoView")
	void ShowSideView();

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

	bool ComputeSidePose(FVector& OutLocation, FRotator& OutRotation) const;

	bool bSide = false;
	bool bHasPose = false;
	FVector SmoothedLocation = FVector::ZeroVector;
	FVector SmoothedAim = FVector::ZeroVector;
};

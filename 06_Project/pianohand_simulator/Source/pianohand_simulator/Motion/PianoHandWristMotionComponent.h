// IK wrist translation playback (optional, off by default).
//
// The IK program exports the wrist path in wrist.csv (x = depth, y = height, z = left-right, cm). The animation import
// keeps the wrist rotation but not the translation, so by default the hand stays in place and only the fingers move.
// Put this component on the hand actor (PH_MH_Hand). In Play, press ToggleKey (default M) to move the hand along the
// IK wrist path in sync with the animation; press again to put it back.
//
// The IK axes are mapped onto the hand's own frame, taken from the mesh's reference pose at BeginPlay:
//     IK x (depth, toward the fingers)  -> hand forward (hand_r -> middle_01_r)
//     IK y (height)                     -> back of the hand (palm normal, dorsal side)
//     IK z (right hand: + = pinky side) -> across the knuckles (index_01_r -> pinky_01_r)
// so the mapping does not depend on how the actor is rotated in the level.
//
// The Flesh actor (the one with UPianoHandFleshInputComponent) is moved together with the hand: the Flesh adapter
// converts Flesh positions with the relative transform between the two, so moving only one would tear the correction.

#pragma once

#include "CoreMinimal.h"
#include "Components/ActorComponent.h"
#include "InputCoreTypes.h"
#include "PianoHandWristMotionComponent.generated.h"

class USkeletalMeshComponent;

UCLASS(ClassGroup = (PianoHand), meta = (BlueprintSpawnableComponent))
class PIANOHAND_SIMULATOR_API UPianoHandWristMotionComponent : public UActorComponent
{
	GENERATED_BODY()

public:
	UPianoHandWristMotionComponent();

	/** Apply the IK wrist translation. Off = the hand stays where it is placed (fingers / wrist rotation only). */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoHand|WristMotion")
	bool bEnabled = false;

	/** Key that toggles bEnabled during Play. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoHand|WristMotion")
	FKey ToggleKey = EKeys::M;

	/** wrist.csv from the IK export, relative to the project directory (or absolute). */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoHand|WristMotion")
	FString WristCsv = TEXT("Saved/IKExport/deb_clai_wrist.csv");

	/** Overall scale of the motion (1 = real size). Lower it if the hand leaves the camera. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoHand|WristMotion", meta = (ClampMin = "0.0", ClampMax = "2.0"))
	float MotionScale = 1.0f;

	/** Per IK axis gain: X = depth, Y = height, Z = left-right. 0 turns an axis off, -1 flips it. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoHand|WristMotion")
	FVector AxisGain = FVector(1.0, 1.0, 1.0);

	/** true = frame 0 of the path is where the hand is placed; false = the path's centre (mean) is (keeps it in frame). */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoHand|WristMotion")
	bool bOriginAtFirstFrame = false;

	/** Exponential smoothing time constant (s) for the offset; 0 = raw IK path. Softens the large leaps. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoHand|WristMotion", meta = (ClampMin = "0.0", ClampMax = "0.5"))
	float SmoothingSeconds = 0.0f;

	/** Also move every actor that has a PianoHandFleshInputComponent (the Flesh actor). Keep on. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoHand|WristMotion")
	bool bMoveFleshActors = true;

	/**
	 * Second hand (left): the hand actor whose IK frame this hand shares (the right hand, PH_MH_Hand). At Play start this
	 * hand and the actors it moves are moved so that this CSV's wrist path sits where the IK put it relative to the
	 * other hand (one anchor for both hands and the keyboard), and the motion uses that hand's axes (AxisGain here is
	 * ignored). Empty = this hand is its own anchor (placed position = its path's centre).
	 */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoHand|WristMotion")
	TObjectPtr<AActor> IkFrameSource;

	/** With IkFrameSource: extra shift in the shared IK frame (cm, X depth / Y height / Z lateral) for fine tuning. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoHand|WristMotion")
	FVector IkFrameOffsetCm = FVector::ZeroVector;

	/** Other actors moved by the same offset. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoHand|WristMotion")
	TArray<TObjectPtr<AActor>> MoveWith;

	/** Optional camera that follows part of the motion (CameraFollow 0 = fixed camera, 1 = locked to the hand). */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoHand|WristMotion")
	TObjectPtr<AActor> FollowCamera;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoHand|WristMotion", meta = (ClampMin = "0.0", ClampMax = "1.0"))
	float CameraFollow = 0.0f;

	/** Print ON / OFF on screen when toggled. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoHand|WristMotion")
	bool bShowStatus = true;

	UFUNCTION(BlueprintCallable, Category = "PianoHand|WristMotion")
	void SetWristMotionEnabled(bool bOn);

	/**
	 * The IK program's world frame placed in the UE world, with the hand at its BASE (unmoved) position: an IK point
	 * (x depth, y height, z lateral, cm) maps to Origin + Depth * x + Height * y + Lateral * z. Works in the editor too
	 * (loads the CSV / reference pose on demand). Used by the keyboard actor to sit under the hand. AxisGain signs are
	 * applied; MotionScale is not (the keyboard is real size).
	 */
	bool GetIkFrame(FVector& OutOrigin, FVector& OutDepth, FVector& OutHeight, FVector& OutLateral);

	/** Current animation time of the hand (s), the clock the IK data and the fingering share. */
	double GetAnimationTime() const;

	virtual void TickComponent(float DeltaTime, ELevelTick TickType, FActorComponentTickFunction* ThisTickFunction) override;

protected:
	virtual void BeginPlay() override;
	virtual void EndPlay(const EEndPlayReason::Type EndPlayReason) override;

private:
	struct FWristKey
	{
		double TimeSeconds = 0.0;
		FVector Ik = FVector::ZeroVector;   // (depth, height, lateral) cm, origin already subtracted
	};

	bool LoadCsv();
	bool BuildHandFrame();
	void PlaceInSourceFrame();
	FVector SampleIk(double TimeSeconds) const;
	double AnimationTime(float DeltaTime);
	void ApplyOffset(const FVector& WorldOffset);

	TArray<FWristKey> Keys;
	TWeakObjectPtr<USkeletalMeshComponent> SkelComp;
	TArray<TPair<TWeakObjectPtr<AActor>, FVector>> Moved;   // actor, base location
	TPair<TWeakObjectPtr<AActor>, FVector> Camera;
	FVector AxisDepth = FVector::ForwardVector;
	FVector AxisHeight = FVector::UpVector;
	FVector AxisLateral = FVector::RightVector;
	FVector IkOrigin = FVector::ZeroVector;      // IK wrist point that sits at the hand's base position
	FVector HandBaseWorld = FVector::ZeroVector; // hand_r (reference pose) in the world when the frame was built
	FVector Smoothed = FVector::ZeroVector;
	double OwnClock = 0.0;
	bool bApplied = false;
	bool bReady = false;
};

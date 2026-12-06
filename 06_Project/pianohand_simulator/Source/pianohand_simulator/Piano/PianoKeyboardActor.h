// 88-key piano keyboard built from engine cubes, laid out exactly like the IK program's keyboard, with key press playback.
//
// Layout (cm), same rules as the IK program's getKeyLayout(): white key width WhiteKeyWidthCm (IK kWhiteKeyWidthCm),
// C4 (MIDI 60) at lateral 0, a black key sits between its two white neighbours shifted by the IK's blackKeyBias
// (times BlackKeyBiasScale). Keep both settings equal to the IK build that exported the animation.
// Key tops are at the IK press heights (white -0.5, black -0.35 IK units, 1 unit = 2.3 / 0.45 cm like the IK's
// kIkUnitPerCm, independent of the key width), so IK fingertips meet the key surfaces.
// Real key lengths: white 15 cm from the front edge (IK depth 0), black 9.5 cm, starting 5.5 cm behind the front edge;
// the IK press points (white 0.8, black 1.3 IK units = 4.1 / 6.6 cm deep) fall on the keys.
//
// Placement: with HandActor set (the hand with the PianoHandWristMotionComponent), the keyboard puts itself in the IK
// world frame mapped onto the hand (same mapping as the wrist motion), so the hand at its base position is where the IK
// wrist path's centre is. Turn bPlaceUnderHand off to place it by hand.
//
// Press playback: reads the fingering DataTable CSV (Pitch, StartMs, KeyHoldMs, Hand) and pushes a key down while its
// note is held, on the hand animation's clock (the same clock the IK export and the fingering use).

#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "InputCoreTypes.h"
#include "PianoKeyboardActor.generated.h"

class UStaticMeshComponent;
class UMaterialInstanceDynamic;
class UPianoHandWristMotionComponent;
class USkeletalMeshComponent;

/** What pushes a key down. */
UENUM(BlueprintType)
enum class EPianoKeyPressMode : uint8
{
	/** The fingering schedule: a key goes down while its note is held, wherever the finger is. */
	Schedule,
	/** The fingers: a key goes down as far as a right-hand fingertip sinks below its top (any finger, any key). */
	Contact,
};

UCLASS()
class PIANOHAND_SIMULATOR_API APianoKeyboardActor : public AActor
{
	GENERATED_BODY()

public:
	APianoKeyboardActor();

	/** The hand actor (PH_MH_Hand) with the wrist motion component: gives the IK frame and the animation clock. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoKeyboard")
	TObjectPtr<AActor> HandActor;

	/** Second hand (the mirrored left hand, PH_MH_Hand_L): its fingertips also press keys in Contact mode. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoKeyboard")
	TObjectPtr<AActor> LeftHandActor;

	/** Put the keyboard in the IK frame under the hand. Off = the actor stays where you put it. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoKeyboard")
	bool bPlaceUnderHand = true;

	/**
	 * White key width (cm) = the IK program's kWhiteKeyWidthCm. Sets the key spacing only; the IK-unit -> cm scale of
	 * the press heights is fixed (2.3 / 0.45, like the IK's kIkUnitPerCm since df14f42). Must match the IK build that
	 * made the animation: 2.34286 (164 / 7 / 10, 01_Design/17 decision A, IK df14f42); 2.3 for IK builds before it.
	 */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoKeyboard|Layout", meta = (ClampMin = "1.5", ClampMax = "3.0"))
	float WhiteKeyWidthCm = 16.4f / 7.0f;                // = 2.34286, IK kWhiteKeyWidthCm

	/**
	 * Scale of the IK's black-key offset (blackKeyBias, C#/F# toward the left, D#/A# toward the right).
	 * 0 = every black key centred on its white-key boundary (01_Design/17 decision B, IK df14f42 and later);
	 * 1 = IK builds before df14f42.
	 */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoKeyboard|Layout", meta = (ClampMin = "0.0", ClampMax = "1.0"))
	float BlackKeyBiasScale = 0.0f;

	/** Fingering DataTable CSV, relative to the project directory (or absolute). */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoKeyboard|Press")
	FString FingeringCsv = TEXT("../../02_Implementation/01_Fingering/results/ue5/deb_clai_polyphonic_result_datatable.csv");

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoKeyboard|Press")
	bool bPressRightHand = true;

	/** Left-hand notes of the fingering. Turn on when the left hand is shown (LeftHandActor), else its keys move on their own. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoKeyboard|Press")
	bool bPressLeftHand = false;

	/** How far a key goes down at the front edge (cm). Real pianos: about 1 cm. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoKeyboard|Press", meta = (ClampMin = "0.0", ClampMax = "3.0"))
	float PressDepthCm = 1.0f;

	/** Time to go fully down / up (s). Schedule mode. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoKeyboard|Press", meta = (ClampMin = "0.001", ClampMax = "0.3"))
	float PressRampSeconds = 0.03f;

	/**
	 * Schedule = keys follow the fingering (default). Contact = keys follow the fingertips of HandActor (and LeftHandActor): a key goes down as
	 * far as a nail tip (minus the pad) sinks below its top. In Contact mode the end of Play logs how many scheduled
	 * notes were really touched and how many keys were pressed with no note ('[PianoKeyboard] contact ...').
	 */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoKeyboard|Press")
	EPianoKeyPressMode PressMode = EPianoKeyPressMode::Schedule;

	/** Key that switches Schedule <-> Contact during Play. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoKeyboard|Press")
	FKey PressModeToggleKey = EKeys::P;

	/** Switch Schedule <-> Contact (also bound to PressModeToggleKey in Play). */
	UFUNCTION(BlueprintCallable, Category = "PianoKeyboard")
	void TogglePressMode();

	UFUNCTION(BlueprintCallable, Category = "PianoKeyboard")
	void SetPressMode(EPianoKeyPressMode NewMode);

	/**
	 * The key area in world space: OutCenter = middle of the keyboard on the white key tops, OutHalfExtentCm = half size
	 * along the actor's X (depth, front edge to back of the white keys) / Y (lowest to highest key) / Z (0).
	 * False until the keys are built.
	 */
	UFUNCTION(BlueprintPure, Category = "PianoKeyboard")
	bool GetKeyArea(FVector& OutCenter, FVector& OutHalfExtentCm) const;

	/** World direction toward the higher keys (the actor's +Y or -Y, see LateralSign). */
	UFUNCTION(BlueprintPure, Category = "PianoKeyboard")
	FVector GetHigherKeysDirection() const;

	/** Contact: the finger pad's lowest point is this far below the nail tip (cm). */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoKeyboard|Press|Contact", meta = (ClampMin = "0.0", ClampMax = "1.5"))
	float ContactPadDropCm = 0.3f;

	/** Contact: a fingertip this far outside a key's width still presses it (half the pad width, cm). */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoKeyboard|Press|Contact", meta = (ClampMin = "0.0", ClampMax = "1.5"))
	float ContactLateralMarginCm = 0.3f;

	/** Contact statistics: a press with no note held counts as early / late when the same finger plays that key within this time (s). */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoKeyboard|Press|Contact", meta = (ClampMin = "0.0", ClampMax = "1.0"))
	float EarlyLateSeconds = 0.3f;

	/** Contact statistics: a key going down again this soon after coming up is the same press (fingertip flicker), not a new one (s). */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoKeyboard|Press|Contact", meta = (ClampMin = "0.0", ClampMax = "0.5"))
	float ReboundSeconds = 0.1f;

	/** Contact: a key counts as pressed (for the statistics) above this fraction of its travel. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoKeyboard|Press|Contact", meta = (ClampMin = "0.05", ClampMax = "1.0"))
	float ContactPressedFraction = 0.3f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoKeyboard|Look")
	FLinearColor WhiteKeyColor = FLinearColor(0.85f, 0.84f, 0.80f);

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoKeyboard|Look")
	FLinearColor BlackKeyColor = FLinearColor(0.015f, 0.015f, 0.015f);

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoKeyboard|Look")
	FLinearColor BodyColor = FLinearColor(0.02f, 0.02f, 0.022f);

	/** Rebuild the keys and re-place the keyboard (editor button). */
	UFUNCTION(CallInEditor, BlueprintCallable, Category = "PianoKeyboard")
	void Rebuild();

	virtual void OnConstruction(const FTransform& Transform) override;
	virtual void Tick(float DeltaSeconds) override;

protected:
	virtual void BeginPlay() override;
	virtual void EndPlay(const EEndPlayReason::Type EndPlayReason) override;

private:
	struct FKeyInfo
	{
		TObjectPtr<UStaticMeshComponent> Comp = nullptr;
		FVector RestLocation = FVector::ZeroVector;
		float PivotDepth = 0.0f;   // distance from the key front to the hinge (cm), for the tilt
		float Amount = 0.0f;       // 0 up .. 1 down
		TArray<FVector2D> Holds;   // (start, end) s, sorted
		int32 Cursor = 0;
		// geometry in actor local cm, for Contact
		bool bBlack = false;
		float Y = 0.0f;            // lateral centre
		float HalfWidth = 0.0f;
		float FrontDepth = 0.0f;   // key starts here (white 0, black BlackFront)
		float Top = 0.0f;          // unpressed top height
		// Contact statistics
		TArray<bool> HoldTouched;  // per Holds entry: a fingertip pressed this key during the note
		TArray<uint8> HoldHand;    // per Holds entry: 0 right, 1 left (fingering Hand column)
		TArray<uint8> HoldFinger;  // per Holds entry: 0 thumb .. 4 pinky, 255 unknown (fingering Finger column)
		TArray<bool> HoldTouchedHand;    // pressed by the hand the fingering gave it
		TArray<bool> HoldTouchedFinger;  // pressed by that hand's finger the fingering gave it
		bool bWasContactDown = false;
		double UpSince = -1.0e9;   // animation time the key last came up (Contact), to ignore rebounds
		int32 StrayPresses = 0;    // contact presses that started with no note of this key held
	};

	void ApplyAmount(FKeyInfo& K);
	/** OutBy[key] = hand * 5 + finger (hand 0 right, 1 left; finger 0 thumb .. 4 pinky) that pushes the key deepest, 255 = none. */
	void ContactTargets(TArray<float>& OutTarget, TArray<uint8>& OutBy) const;
	bool IsFingerBusy(int32 Hand, int32 Finger, double Time) const;
	/** Why a key went down with no note held: 0 early (this finger plays this key next), 1 late (it just played it),
	 *  2 wrong key (the finger is playing another note), 3 resting finger. */
	int32 ClassifyStray(int32 Hand, int32 Finger, int32 Key, double Time) const;
	void ResetContactStats();
	void LogContactStats(double UpToTime) const;

	void BuildKeys();
	void PlaceUnderHand();
	void LoadNotes();
	UStaticMeshComponent* AddBox(const FName& Name, const FVector& Center, const FVector& SizeCm, UMaterialInstanceDynamic* Mat);
	UPianoHandWristMotionComponent* FindWrist() const;

	UPROPERTY(Transient)
	TArray<TObjectPtr<UStaticMeshComponent>> Parts;

	UPROPERTY(Transient)
	TObjectPtr<UMaterialInstanceDynamic> WhiteMat;

	UPROPERTY(Transient)
	TObjectPtr<UMaterialInstanceDynamic> BlackMat;

	UPROPERTY(Transient)
	TObjectPtr<UMaterialInstanceDynamic> BodyMat;

	TArray<FKeyInfo> KeyInfo;   // index = pitch - 21
	float LateralSign = 1.0f;   // +1 when the IK lateral axis is the actor's +Y
	double LastTime = -1.0;
	double MaxTimeSeen = 0.0;
	double ContactStartTime = -1.0;   // animation time Contact mode was switched on in this pass (statistics window)
	struct FFingerNote { double Start = 0.0; double End = 0.0; int32 Key = INDEX_NONE; };
	TArray<FFingerNote> FingerNotes[2][5];   // each hand / finger's notes, sorted by start
	int32 StrayBy[2][5][4] = {};            // presses with no note held: [hand][finger][ClassifyStray]
	int32 Rebounds = 0;                     // presses within ReboundSeconds of the key coming up (not counted as presses)
};

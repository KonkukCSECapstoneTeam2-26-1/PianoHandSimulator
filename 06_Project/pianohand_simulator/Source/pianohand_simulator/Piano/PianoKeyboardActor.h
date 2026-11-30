// 88-key piano keyboard built from engine cubes, laid out exactly like the IK program's keyboard, with key press playback.
//
// Layout (cm), same rules as the IK program's getKeyLayout(): white key width 2.3 (kWhiteKeyWidth 0.45 = 2.3 cm),
// C4 (MIDI 60) at lateral 0, a black key sits between its two white neighbours shifted by the IK's blackKeyBias.
// Key tops are at the IK press heights (white -0.5, black -0.35 IK units), so IK fingertips meet the key surfaces.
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
#include "PianoKeyboardActor.generated.h"

class UStaticMeshComponent;
class UMaterialInstanceDynamic;
class UPianoHandWristMotionComponent;

UCLASS()
class PIANOHAND_SIMULATOR_API APianoKeyboardActor : public AActor
{
	GENERATED_BODY()

public:
	APianoKeyboardActor();

	/** The hand actor (PH_MH_Hand) with the wrist motion component: gives the IK frame and the animation clock. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoKeyboard")
	TObjectPtr<AActor> HandActor;

	/** Put the keyboard in the IK frame under the hand. Off = the actor stays where you put it. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoKeyboard")
	bool bPlaceUnderHand = true;

	/** Fingering DataTable CSV, relative to the project directory (or absolute). */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoKeyboard|Press")
	FString FingeringCsv = TEXT("../../02_Implementation/01_Fingering/results/ue5/deb_clai_polyphonic_result_datatable.csv");

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoKeyboard|Press")
	bool bPressRightHand = true;

	/** The left hand is not shown, so its keys would move on their own. Off by default. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoKeyboard|Press")
	bool bPressLeftHand = false;

	/** How far a key goes down at the front edge (cm). Real pianos: about 1 cm. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoKeyboard|Press", meta = (ClampMin = "0.0", ClampMax = "3.0"))
	float PressDepthCm = 1.0f;

	/** Time to go fully down / up (s). */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoKeyboard|Press", meta = (ClampMin = "0.001", ClampMax = "0.3"))
	float PressRampSeconds = 0.03f;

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

private:
	struct FKeyInfo
	{
		TObjectPtr<UStaticMeshComponent> Comp = nullptr;
		FVector RestLocation = FVector::ZeroVector;
		float PivotDepth = 0.0f;   // distance from the key front to the hinge (cm), for the tilt
		float Amount = 0.0f;       // 0 up .. 1 down
		TArray<FVector2D> Holds;   // (start, end) s, sorted
		int32 Cursor = 0;
	};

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
};

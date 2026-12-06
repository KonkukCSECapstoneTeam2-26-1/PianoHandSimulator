// One song for the hands: both hands' animations, the CSVs the wrist motion and the keyboard read, and the audio.
//
// Made by the song pipeline (editor menu PianoHand > Add song, Scripts/song_pipeline/ue_song_tools.py) in
// /Game/PianoHand/Songs/<id>/DA_Song_<id>. APianoSongDirector finds every song asset under /Game/PianoHand/Songs at
// Play, so adding a song never changes the level.

#pragma once

#include "CoreMinimal.h"
#include "Engine/DataAsset.h"
#include "PianoSongAsset.generated.h"

class UAnimSequence;
class USoundBase;

UCLASS(BlueprintType)
class PIANOHAND_SIMULATOR_API UPianoSongAsset : public UPrimaryDataAsset
{
	GENERATED_BODY()

public:
	/** Shown on screen when the song starts. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Song")
	FString DisplayName;

	/** Right-hand animation (PH_MH_Hand and the right Flesh actor). */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Song")
	TObjectPtr<UAnimSequence> RightAnim;

	/** Left-hand animation (PH_MH_Hand_L and the left Flesh actor). Empty = the left hand is not changed. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Song")
	TObjectPtr<UAnimSequence> LeftAnim;

	/** Wrist path CSVs (relative to the project folder), read by UPianoHandWristMotionComponent. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Song")
	FString RightWristCsv;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Song")
	FString LeftWristCsv;

	/** Fingering DataTable CSV (relative to the project folder), read by APianoKeyboardActor. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Song")
	FString FingeringCsv;

	/** Audio, starting at the animation's time 0. Empty = silent. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Song")
	TObjectPtr<USoundBase> Audio;

	/** Animation length (s). */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Song|Info")   // EditAnywhere: the import script sets it (Visible = read-only in Python)
	float LengthSeconds = 0.0f;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Song|Info")   // EditAnywhere: the import script sets it (Visible = read-only in Python)
	int32 NoteCount = 0;

	/** Where it came from: MIDI file, when it was made, the fingering / IK commits (song.json). */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Song|Info")   // EditAnywhere: the import script sets it (Visible = read-only in Python)
	FString Source;

	/** Song id = asset name without DA_Song_ (the name used by the song list / SetNextSong). */
	FString GetSongId() const;
};

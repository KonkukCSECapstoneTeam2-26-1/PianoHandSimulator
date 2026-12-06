// Plays one song (UPianoSongAsset) on both hands, the keyboard and the audio, and switches songs in Play.
//
// Place one in L_PianoHandFinal (editor menu PianoHand > Set up song director). At Play, before any BeginPlay, it
// picks the song - SetNextSong() (the editor menu's "play this song"), else StartSong, else the first song found under
// SongFolder - and hands it out:
//   - RightAnim / LeftAnim to every skeletal mesh of RightHandActors / LeftHandActors (hand + Flesh actor)
//   - RightWristCsv / LeftWristCsv to the wrist motion component on those actors, FingeringCsv to the keyboard
//   - Audio to its own audio component, kept in step with the right hand's animation clock (restarted when the clip
//     loops or drifts more than ResyncSeconds, paused while the clip is paused)
// SongListKey (default Tab) opens a song list on the left of the screen (Slate, mouse). Clicking a song restarts the
// level with it: every component reads its song at BeginPlay (the keyboard and the wrist motion place themselves from
// the song's wrist path, the Flesh solvers start fresh), so a restart is the clean switch.
// No song assets: nothing is changed and the level plays what it was set up with.

#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "InputCoreTypes.h"
#include "PianoSongDirector.generated.h"

class UAudioComponent;
class UPianoSongAsset;
class APianoKeyboardActor;
class USkeletalMeshComponent;
class SWidget;

UCLASS()
class PIANOHAND_SIMULATOR_API APianoSongDirector : public AActor
{
	GENERATED_BODY()

public:
	APianoSongDirector();

	/** Right hand (PH_MH_Hand) and the right Flesh actor. The first one with a wrist motion component gets RightWristCsv. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoSong")
	TArray<TObjectPtr<AActor>> RightHandActors;

	/** Left hand (PH_MH_Hand_L) and the left Flesh actor (HandFleshAsset_L). */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoSong")
	TArray<TObjectPtr<AActor>> LeftHandActors;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoSong")
	TObjectPtr<APianoKeyboardActor> Keyboard;

	/** Where the song assets are (searched with subfolders). */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoSong")
	FString SongFolder = TEXT("/Game/PianoHand/Songs");

	/** Song id to start with (DA_Song_<id>); empty = the first one by name. SetNextSong() overrides it. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoSong")
	FString StartSong;

	/** Opens / closes the song list. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoSong")
	FKey SongListKey = EKeys::Tab;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoSong|Audio")
	bool bPlayAudio = true;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoSong|Audio", meta = (ClampMin = "0.0", ClampMax = "2.0"))
	float Volume = 1.0f;

	/** Audio shift (s): + = the sound comes earlier than the hands. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoSong|Audio", meta = (ClampMin = "-1.0", ClampMax = "1.0"))
	float AudioLeadSeconds = 0.0f;

	/** Restart the sound at the animation time when they drift apart more than this (s). */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "PianoSong|Audio", meta = (ClampMin = "0.02", ClampMax = "1.0"))
	float ResyncSeconds = 0.12f;

	/** The song to play at the next Play / level restart (kept until changed; empty = StartSong). Editor menu uses it. */
	UFUNCTION(BlueprintCallable, Category = "PianoSong")
	static void SetNextSong(const FString& SongId);

	UFUNCTION(BlueprintPure, Category = "PianoSong")
	static FString GetNextSong();

	/** Restart the level with this song (everything starts fresh). */
	UFUNCTION(BlueprintCallable, Category = "PianoSong")
	void PlaySong(const FString& SongId);

	UFUNCTION(BlueprintCallable, Category = "PianoSong")
	void ShowSongList(bool bShow);

	UFUNCTION(BlueprintPure, Category = "PianoSong")
	bool IsSongListShown() const { return ListWidget.IsValid(); }

	UFUNCTION(BlueprintPure, Category = "PianoSong")
	UPianoSongAsset* GetCurrentSong() const { return Current; }

	virtual void PostInitializeComponents() override;
	virtual void Tick(float DeltaSeconds) override;

protected:
	virtual void BeginPlay() override;
	virtual void EndPlay(const EEndPlayReason::Type EndPlayReason) override;

private:
	UPROPERTY(VisibleAnywhere, Category = "PianoSong")
	TObjectPtr<UAudioComponent> Audio;

	UPROPERTY(Transient)
	TArray<TObjectPtr<UPianoSongAsset>> Songs;

	UPROPERTY(Transient)
	TObjectPtr<UPianoSongAsset> Current;

	void FindSongs();
	void ApplySong(UPianoSongAsset* Song);
	USkeletalMeshComponent* ClockMesh() const;
	TSharedRef<SWidget> BuildSongList();

	TSharedPtr<SWidget> ListWidget;    // in the game viewport while shown (an SWeakWidget around ListContent)
	TSharedPtr<SWidget> ListContent;   // the panel itself: SWeakWidget does not keep it alive, this does

	bool bAudioStarted = false;
	bool bAudioPaused = false;
	double AudioStartWorldTime = 0.0;   // world time at which the sound was at its time 0
	double LastAnimTime = -1.0;
};

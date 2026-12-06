#include "PianoSongAsset.h"

FString UPianoSongAsset::GetSongId() const
{
	FString Id = GetName();
	Id.RemoveFromStart(TEXT("DA_Song_"));
	return Id;
}
